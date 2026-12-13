import asyncio
import json

from app.agents.discovery.website_explorer import WebsiteExplorer


async def main():

    explorer = WebsiteExplorer(
        allowed_domains=["example.com"]
    )

    result = await explorer.discover(
        "https://example.com"
    )

    print(json.dumps(result, indent=4))


if __name__ == "__main__":
    asyncio.run(main())