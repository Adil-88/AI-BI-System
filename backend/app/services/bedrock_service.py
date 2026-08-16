import json
import logging

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app

logger = logging.getLogger(__name__)

MAX_TOKENS = 1024

# Maps Bedrock/Converse ClientError codes to a clean, user-facing message -
# never surface the raw boto3 exception (stack trace, AWS request IDs, etc.)
# to the chat UI.
_ERROR_MESSAGES = {
    "ThrottlingException": "The AI assistant is receiving too many requests right now. Please try again in a moment.",
    "ModelTimeoutException": "The AI assistant took too long to respond. Please try again.",
    "ServiceUnavailableException": "The AI assistant is temporarily unavailable. Please try again shortly.",
    "AccessDeniedException": "The AI assistant isn't configured correctly (access denied). Please contact an administrator.",
    "ValidationException": "The AI assistant couldn't process this request.",
    "ModelNotReadyException": "The AI assistant is still starting up. Please try again in a moment.",
}
_DEFAULT_ERROR_MESSAGE = "The AI assistant is temporarily unavailable. Please try again later."

# ConverseStream reports a failure that happens *after* the HTTP response
# has already started (so it can't be raised as a normal ClientError) as a
# regular event in the stream instead, keyed by the exception's camelCase
# shape name. Mapped the same way as _ERROR_MESSAGES above, plus one entry
# (modelStreamErrorException) that only exists in the streaming API.
_STREAM_ERROR_MESSAGES = {
    "throttlingException": _ERROR_MESSAGES["ThrottlingException"],
    "modelStreamErrorException": "The AI assistant hit an error while responding. Please try again.",
    "internalServerException": _DEFAULT_ERROR_MESSAGE,
    "validationException": _ERROR_MESSAGES["ValidationException"],
    "serviceUnavailableException": _ERROR_MESSAGES["ServiceUnavailableException"],
}


class BedrockError(Exception):
    """A Bedrock/Converse failure with a message safe to show the end user."""


def _get_client():
    # Credentials come from boto3's default credential chain (the EC2
    # instance role on Elastic Beanstalk, or the local AWS CLI
    # profile/environment when developing locally) - not from
    # Config.AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY. Those are left unset
    # on purpose on EB, and passing them in here used to resolve to empty
    # strings, which forces boto3 to try authenticating with an empty key
    # pair instead of falling back to the instance role - the cause of a
    # real "UnrecognizedClientException: The security token included in
    # the request is invalid." failure. Do not add them back here.
    return boto3.client(
        "bedrock-runtime",
        region_name=current_app.config["AWS_REGION"],
    )


def converse(messages, system=None, tool_config=None):
    """Call the Bedrock Converse API and return the raw response dict.

    Raises BedrockError (with a user-safe message) on any AWS-side failure.
    """
    client = _get_client()

    kwargs = {
        "modelId": current_app.config["BEDROCK_MODEL_ID"],
        "messages": messages,
        "inferenceConfig": {"maxTokens": MAX_TOKENS},
    }
    if system:
        kwargs["system"] = system
    if tool_config:
        kwargs["toolConfig"] = tool_config

    try:
        return client.converse(**kwargs)
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        logger.error("Bedrock Converse ClientError [%s]: %s", error_code, exc)
        raise BedrockError(_ERROR_MESSAGES.get(error_code, _DEFAULT_ERROR_MESSAGE)) from exc
    except BotoCoreError as exc:
        logger.error("Bedrock Converse connection error: %s", exc)
        raise BedrockError("Could not reach the AI assistant. Please check your connection and try again.") from exc


def converse_stream(messages, system=None, tool_config=None):
    """Call the Bedrock ConverseStream API and return the raw event stream
    iterator (pass it to consume_stream below).

    Raises BedrockError immediately if the request itself can't even start
    (auth, validation, etc.) - once streaming has actually begun, a failure
    instead arrives as an event within the stream (see consume_stream),
    since the HTTP response is already committed by that point.
    """
    client = _get_client()

    kwargs = {
        "modelId": current_app.config["BEDROCK_MODEL_ID"],
        "messages": messages,
        "inferenceConfig": {"maxTokens": MAX_TOKENS},
    }
    if system:
        kwargs["system"] = system
    if tool_config:
        kwargs["toolConfig"] = tool_config

    try:
        response = client.converse_stream(**kwargs)
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        logger.error("Bedrock ConverseStream ClientError [%s]: %s", error_code, exc)
        raise BedrockError(_ERROR_MESSAGES.get(error_code, _DEFAULT_ERROR_MESSAGE)) from exc
    except BotoCoreError as exc:
        logger.error("Bedrock ConverseStream connection error: %s", exc)
        raise BedrockError("Could not reach the AI assistant. Please check your connection and try again.") from exc

    return response["stream"]


def _stream_exception_message(event):
    """If a ConverseStream event represents a mid-stream failure, return a
    user-safe message for it; otherwise None.
    """
    for key, message in _STREAM_ERROR_MESSAGES.items():
        if key in event:
            logger.error("Bedrock ConverseStream stream error [%s]: %s", key, event[key])
            return message
    return None


def consume_stream(stream):
    """Consume a ConverseStream event iterator, yielding ("delta", text) as
    soon as a chunk of visible reply text is safe to show, and finally
    `return`-ing (message, stop_reason) - the same shape converse() returns
    in one shot - once the stream ends (retrieve it via
    `result = yield from consume_stream(stream)` from another generator, or
    by manually driving this with next()/StopIteration).

    A text delta is only ever yielded if no tool-use block has appeared yet
    in this same message. Content blocks arrive strictly in order and fully
    complete before the next one starts, so once a toolUse block's start
    event is seen, every block before it is confirmed final - but a model
    that requests a tool can't also resume talking afterward in that same
    turn, so this simple flag is enough to tell "plain text turn, safe to
    stream live" apart from "this turn is resolving a tool call" as early
    as possible without any lookahead/buffering.
    """
    role = "assistant"
    content_blocks = {}
    stop_reason = None
    tool_use_seen = False

    for event in stream:
        error_message = _stream_exception_message(event)
        if error_message:
            raise BedrockError(error_message)

        if "messageStart" in event:
            role = event["messageStart"].get("role", role)

        elif "contentBlockStart" in event:
            index = event["contentBlockStart"]["contentBlockIndex"]
            start = event["contentBlockStart"].get("start") or {}
            if "toolUse" in start:
                tool_use_seen = True
                tool_use = start["toolUse"]
                content_blocks[index] = {
                    "toolUse": {
                        "toolUseId": tool_use["toolUseId"],
                        "name": tool_use["name"],
                        "_input_json": "",
                    }
                }
            else:
                content_blocks[index] = {"text": ""}

        elif "contentBlockDelta" in event:
            index = event["contentBlockDelta"]["contentBlockIndex"]
            delta = event["contentBlockDelta"].get("delta") or {}
            block = content_blocks.setdefault(index, {"text": ""})
            if "text" in delta:
                chunk = delta["text"]
                block["text"] = block.get("text", "") + chunk
                if not tool_use_seen:
                    yield ("delta", chunk)
            elif "toolUse" in delta:
                tool_use_block = block.setdefault("toolUse", {})
                tool_use_block["_input_json"] = tool_use_block.get("_input_json", "") + delta["toolUse"].get(
                    "input", ""
                )

        elif "contentBlockStop" in event:
            index = event["contentBlockStop"]["contentBlockIndex"]
            block = content_blocks.get(index)
            if block and "toolUse" in block:
                raw_json = block["toolUse"].pop("_input_json", "")
                block["toolUse"]["input"] = json.loads(raw_json) if raw_json else {}

        elif "messageStop" in event:
            stop_reason = event["messageStop"].get("stopReason")

    ordered_blocks = [content_blocks[index] for index in sorted(content_blocks.keys())]
    return {"role": role, "content": ordered_blocks}, stop_reason
