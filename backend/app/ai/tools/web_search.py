"""
Web Search Tool
---------------
Provides live web and market search capabilities for competitor research,
industry benchmarks, pricing comparisons, and trending market data.
Supports Tavily, SerpAPI, DuckDuckGo, and direct HTTP fallbacks.
"""

import os
import re
import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def _search_tavily(query: str, max_results: int = 5) -> Optional[List[Dict[str, str]]]:
    """Attempts search using Tavily API if TAVILY_API_KEY is available."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return None

    try:
        import httpx

        response = httpx.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
                "include_answer": True,
            },
            timeout=10.0,
        )
        if response.status_code == 200:
            data = response.json()
            results = []
            for item in data.get("results", []):
                results.append({
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "snippet": item.get("content", ""),
                })
            return results
    except Exception as e:
        logger.warning(f"Tavily search failed: {e}")
    return None


def _search_serpapi(query: str, max_results: int = 5) -> Optional[List[Dict[str, str]]]:
    """Attempts search using SerpAPI if SERPAPI_API_KEY is available."""
    api_key = os.getenv("SERPAPI_API_KEY")
    if not api_key:
        return None

    try:
        import httpx

        response = httpx.get(
            "https://serpapi.com/search",
            params={
                "q": query,
                "api_key": api_key,
                "num": max_results,
                "engine": "google",
            },
            timeout=10.0,
        )
        if response.status_code == 200:
            data = response.json()
            results = []
            for item in data.get("organic_results", [])[:max_results]:
                results.append({
                    "title": item.get("title", ""),
                    "url": item.get("link", ""),
                    "snippet": item.get("snippet", ""),
                })
            return results
    except Exception as e:
        logger.warning(f"SerpAPI search failed: {e}")
    return None


def _search_ddg_library(query: str, max_results: int = 5) -> Optional[List[Dict[str, str]]]:
    """Attempts search using duckduckgo_search or ddgs package if available."""
    try:
        try:
            from ddgs import DDGS
            with DDGS() as ddgs:
                raw_results = list(ddgs.text(query, max_results=max_results))
                return [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("href", "") or r.get("link", ""),
                        "snippet": r.get("body", ""),
                    }
                    for r in raw_results
                ]
        except ImportError:
            from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                raw_results = list(ddgs.text(query, max_results=max_results))
                return [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("href", "") or r.get("link", ""),
                        "snippet": r.get("body", ""),
                    }
                    for r in raw_results
                ]
    except Exception as e:
        logger.debug(f"DuckDuckGo search package unavailable or failed: {e}")
        return None


def _search_duckduckgo_instant_api(query: str) -> Optional[List[Dict[str, str]]]:
    """Queries DuckDuckGo Instant Answer API for quick entity and topic information."""
    try:
        import httpx

        resp = httpx.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "0"},
            timeout=8.0,
            headers={"User-Agent": "StartupCofounderBot/1.0"},
        )
        if resp.status_code == 200:
            data = resp.json()
            results = []
            heading = data.get("Heading", "")
            abstract = data.get("AbstractText", "")
            abstract_url = data.get("AbstractURL", "")

            if abstract:
                results.append({
                    "title": heading or query,
                    "url": abstract_url or "https://duckduckgo.com",
                    "snippet": abstract,
                })

            for topic in data.get("RelatedTopics", [])[:4]:
                if isinstance(topic, dict) and "Text" in topic and "FirstURL" in topic:
                    results.append({
                        "title": topic.get("Text", "")[:60] + "...",
                        "url": topic.get("FirstURL", ""),
                        "snippet": topic.get("Text", ""),
                    })

            if results:
                return results
    except Exception as e:
        logger.debug(f"DuckDuckGo instant API failed: {e}")
    return None


def _search_duckduckgo_html(query: str, max_results: int = 5) -> Optional[List[Dict[str, str]]]:
    """Queries DuckDuckGo HTML Lite version as a resilient web fallback."""
    try:
        import httpx

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        resp = httpx.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers=headers,
            timeout=8.0,
            follow_redirects=True,
        )
        if resp.status_code == 200:
            html = resp.text
            results = []
            matches = re.findall(
                r'<a class="result__url" href="([^"]+)".*?<a class="result__snippet[^"]*"[^>]*>(.*?)</a>',
                html,
                re.DOTALL,
            )
            for url, snippet in matches[:max_results]:
                clean_snippet = re.sub(r"<[^>]+>", "", snippet).strip()
                results.append({
                    "title": clean_snippet[:50] + "...",
                    "url": url.strip(),
                    "snippet": clean_snippet,
                })
            if results:
                return results
    except Exception as e:
        logger.debug(f"DuckDuckGo HTML fallback search failed: {e}")
    return None


def search_web(query: str, max_results: int = 5) -> str:
    """
    Performs an external web search using available search backends with automatic fallbacks.

    Args:
        query: Search term or market research query.
        max_results: Maximum number of links/snippets to return (default: 5).

    Returns:
        Structured Markdown string containing search results, URLs, and summaries.
    """
    if not query or not query.strip():
        return "Please provide a valid, non-empty search query."

    clean_query = query.strip()
    logger.info(f"Executing web search for: '{clean_query}'")

    # 1. Try Tavily (if API key configured)
    results = _search_tavily(clean_query, max_results=max_results)

    # 2. Try SerpAPI (if API key configured)
    if not results:
        results = _search_serpapi(clean_query, max_results=max_results)

    # 3. Try DuckDuckGo Library
    if not results:
        results = _search_ddg_library(clean_query, max_results=max_results)

    # 4. Try DuckDuckGo Instant Answer API
    if not results:
        results = _search_duckduckgo_instant_api(clean_query)

    # 5. Try DuckDuckGo HTML Lite
    if not results:
        results = _search_duckduckgo_html(clean_query, max_results=max_results)

    if not results:
        return (
            f"No direct web search results were found for query: '{clean_query}'. "
            "External network connectivity may be restricted or no matching pages were discovered."
        )

    formatted_output = [f"### Web Search Results for: **{clean_query}**\n"]
    for i, res in enumerate(results[:max_results], start=1):
        title = res.get("title", f"Result {i}").strip()
        url = res.get("url", "").strip()
        snippet = res.get("snippet", "").strip()

        if url.startswith(("http://", "https://")):
            try:
                from app.ai.tools.rag_tool import record_turn_source

                record_turn_source(
                    title=title or url,
                    url=url,
                    kind="web_search",
                    snippet=snippet,
                )
            except Exception:
                pass

        block = f"{i}. **{title}**\n   - URL: {url}\n   - Summary: {snippet}"
        formatted_output.append(block)

    return "\n\n".join(formatted_output)


class WebSearchInput(BaseModel):
    query: str = Field(
        ...,
        description="The web search query, competitor name, market metric, or industry topic to search online for.",
    )
    max_results: int = Field(
        default=5,
        description="Maximum number of search result summaries to return (between 1 and 10).",
    )


@tool("web_search", args_schema=WebSearchInput)
def web_search_tool(query: str, max_results: int = 5) -> str:
    """
    Search the live web for external information, market benchmarks, competitor intelligence,
    pricing, industry trends, and latest statistics.
    Use this tool when you need up-to-date real-world facts outside the internal brand memory.
    """
    return search_web(query=query, max_results=max_results)


# Aliases
web_search = web_search_tool
