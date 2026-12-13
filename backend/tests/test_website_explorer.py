import pytest

from app.agents.discovery.website_explorer import WebsiteExplorer


def test_allowed_domain():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert explorer._is_allowed_domain(
        "https://example.com"
    )

    assert explorer._is_allowed_domain(
        "https://api.example.com"
    )


def test_disallowed_domain():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert not explorer._is_allowed_domain(
        "https://anotherwebsite.com"
    )


def test_substring_domain_attack():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert not explorer._is_allowed_domain(
        "https://example.com.attacker.com"
    )


def test_missing_hostname():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert not explorer._is_allowed_domain(
        "not-a-valid-url"
    )


def test_non_http_scheme_rejected():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert not explorer._is_allowed_domain(
        "javascript:alert(1)"
    )

    assert not explorer._is_allowed_domain(
        "file:///etc/passwd"
    )


def test_url_normalization():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    assert explorer._normalize_url(
        "https://example.com/page#section"
    ) == "https://example.com/page"


def test_invalid_crawl_limits():

    with pytest.raises(ValueError):
        WebsiteExplorer(
            allowed_domains=["example.com"],
            max_pages=0,
        )

    with pytest.raises(ValueError):
        WebsiteExplorer(
            allowed_domains=["example.com"],
            max_depth=-1,
        )


def test_empty_allowed_domains():

    with pytest.raises(ValueError):
        WebsiteExplorer(
            allowed_domains=[]
        )


@pytest.mark.asyncio
async def test_discovery_rejects_unauthorized_domain():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    with pytest.raises(ValueError):
        await explorer.discover(
            "https://anotherwebsite.com"
        )