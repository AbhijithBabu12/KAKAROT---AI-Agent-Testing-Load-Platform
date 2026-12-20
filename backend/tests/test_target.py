import pytest
from pydantic import ValidationError

from app.agents.schemas.target import Target, TargetEnvironment


def test_valid_target():
    target = Target(
        name="IPL Auction Platform",
        target_url="https://example.com",
        environment=TargetEnvironment.STAGING,
        objective="Test the IPL auction bidding workflow",
        allowed_domains=["example.com"],
        max_virtual_users=20,
        max_requests_per_second=10,
        max_duration_seconds=120,
    )

    assert target.name == "IPL Auction Platform"
    assert target.max_virtual_users == 20
    assert target.environment == TargetEnvironment.STAGING


def test_default_limits():
    target = Target(
        name="Test Application",
        target_url="https://example.com",
        objective="Test application functionality",
    )

    assert target.max_virtual_users == 5
    assert target.max_requests_per_second == 5
    assert target.max_duration_seconds == 60


def test_invalid_virtual_users():
    with pytest.raises(ValidationError):
        Target(
            name="Test Application",
            target_url="https://example.com",
            objective="Test application functionality",
            max_virtual_users=501,
        )


def test_invalid_url():
    with pytest.raises(ValidationError):
        Target(
            name="Test Application",
            target_url="not-a-valid-url",
            objective="Test application functionality",
        )


def test_domain_normalization():
    target = Target(
        name="Test Application",
        target_url="https://example.com",
        objective="Test application functionality",
        allowed_domains=[" Example.COM ", "API.Example.COM"],
    )

    assert target.allowed_domains == [
        "example.com",
        "api.example.com",
    ]