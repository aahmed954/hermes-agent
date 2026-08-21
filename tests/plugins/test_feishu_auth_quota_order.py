"""Function-level regression proof for Feishu webhook auth/quota ordering."""

import asyncio
import hashlib
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

from gateway.config import PlatformConfig
from plugins.platforms.feishu.adapter import FeishuAdapter


class _RequestContent:
    def __init__(self, body: bytes) -> None:
        self._body = body

    async def readexactly(self, size: int) -> bytes:
        if len(self._body) < size:
            raise asyncio.IncompleteReadError(self._body, size)
        return self._body[:size]


def _request(body: bytes, signature: str) -> SimpleNamespace:
    return SimpleNamespace(
        remote="203.0.113.24",
        content_length=len(body),
        headers={
            "Content-Type": "application/json",
            "x-lark-request-timestamp": "1700000000",
            "x-lark-request-nonce": "quota-order-proof",
            "x-lark-signature": signature,
        },
        content=_RequestContent(body),
    )


def test_invalid_signature_is_rejected_before_delivery_quota_is_charged() -> None:
    """Invalid auth returns 401 without invoking or recording a quota charge."""
    encrypt_key = "function-test-encrypt-key"
    body = json.dumps({"header": {"event_type": "unknown"}}).encode()

    with patch.dict(os.environ, {}, clear=True):
        rejected_adapter = FeishuAdapter(
            PlatformConfig(extra={"app_id": "cli_function_test", "encrypt_key": encrypt_key})
        )
        with patch.object(
            rejected_adapter,
            "_check_webhook_rate_limit",
            wraps=rejected_adapter._check_webhook_rate_limit,
        ) as rejected_quota_charge:
            rejected = asyncio.run(
                rejected_adapter._handle_webhook_request(_request(body, "invalid-signature"))
            )

        assert rejected.status == 401
        assert rejected.text == "Invalid signature"
        rejected_quota_charge.assert_not_called()
        assert rejected_adapter._webhook_rate_counts == {}

        # Positive control: the same valid request shape reaches and records the
        # quota charge once authentication succeeds.
        accepted_adapter = FeishuAdapter(
            PlatformConfig(extra={"app_id": "cli_function_test", "encrypt_key": encrypt_key})
        )
        valid_signature = hashlib.sha256(
            b"1700000000quota-order-proof" + encrypt_key.encode() + body
        ).hexdigest()
        with patch.object(
            accepted_adapter,
            "_check_webhook_rate_limit",
            wraps=accepted_adapter._check_webhook_rate_limit,
        ) as accepted_quota_charge:
            accepted = asyncio.run(
                accepted_adapter._handle_webhook_request(_request(body, valid_signature))
            )

        assert accepted.status == 200
        accepted_quota_charge.assert_called_once_with(
            "cli_function_test:/feishu/webhook:203.0.113.24"
        )
        assert [count for count, _started_at in accepted_adapter._webhook_rate_counts.values()] == [1]
