#!/usr/bin/env python3
"""Web UI for browsing MTG cards in Elasticsearch."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from math import ceil
from typing import Any

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, url_for

from es_client import get_elasticsearch

load_dotenv()

app = Flask(__name__)
PAGE_SIZE = int(os.getenv("PAGE_SIZE", "100"))
TOP_EXPENSIVE_OPTIONS = (100, 250, 500, 1000)
DEFAULT_TOP_EXPENSIVE = 250

USD_PRICE_SORT: dict[str, Any] = {
    "_script": {
        "type": "number",
        "script": {
            "source": (
                "if (doc['prices.usd'].size() == 0) return 0; "
                "return Double.parseDouble(doc['prices.usd'].value);"
            ),
        },
        "order": "desc",
    }
}

USD_PRICE_QUERY: dict[str, Any] = {
    "bool": {
        "filter": [{"exists": {"field": "prices.usd"}}],
        "must_not": [{"term": {"prices.usd": ""}}],
    }
}

MTG_COLORS = ("W", "U", "B", "R", "G")
COLORLESS_CODE = "C"
SEARCH_TYPES: dict[str, tuple[str, str]] = {
    "name": ("name", "Name"),
    "oracle": ("oracle_text", "Oracle Text"),
}
DEFAULT_SEARCH_TYPE = "name"


def card_image_uri(card: dict[str, Any]) -> str | None:
    image_uris = card.get("image_uris")
    if image_uris:
        return image_uris.get("normal") or image_uris.get("small")

    for face in card.get("card_faces") or []:
        face_images = face.get("image_uris")
        if face_images:
            return face_images.get("normal") or face_images.get("small")

    return None


def get_card_by_id(es: Any, index: str, card_id: str) -> dict[str, Any] | None:
    response = es.search(
        index=index,
        query={"term": {"id": card_id}},
        size=1,
    )
    hits = response["hits"]["hits"]
    return hits[0]["_source"] if hits else None


@dataclass
class Pagination:
    page: int
    per_page: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, ceil(self.total / self.per_page)) if self.total else 1

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def start(self) -> int:
        if not self.total:
            return 0
        return self.offset + 1

    @property
    def end(self) -> int:
        return min(self.offset + self.per_page, self.total)


def parse_page() -> int:
    return max(1, request.args.get("page", 1, type=int) or 1)


def parse_color_identity() -> list[str]:
    parts = [value.strip().upper() for value in request.args.getlist("colors") if value.strip()]
    if not parts and request.args.get("colors"):
        parts = [
            part.strip().upper()
            for part in request.args.get("colors", "").replace(" ", "").split(",")
            if part.strip()
        ]

    if not parts:
        return []

    if COLORLESS_CODE in parts:
        return [COLORLESS_CODE]

    selected: list[str] = []
    for part in parts:
        if part in MTG_COLORS and part not in selected:
            selected.append(part)

    return sorted(selected, key=lambda color: MTG_COLORS.index(color))


def parse_expensive_limit() -> int:
    limit = request.args.get("limit", DEFAULT_TOP_EXPENSIVE, type=int) or DEFAULT_TOP_EXPENSIVE
    if limit not in TOP_EXPENSIVE_OPTIONS:
        return DEFAULT_TOP_EXPENSIVE
    return limit


def parse_search_type() -> str:
    search_type = request.args.get("type", DEFAULT_SEARCH_TYPE).strip().lower()
    return search_type if search_type in SEARCH_TYPES else DEFAULT_SEARCH_TYPE


def build_color_identity_filters(colors: list[str]) -> list[dict[str, Any]]:
    if not colors:
        return []

    if colors == [COLORLESS_CODE]:
        return [
            {
                "script": {
                    "script": {
                        "source": "doc['color_identity'].size() == 0",
                    }
                }
            }
        ]

    return [{"term": {"color_identity": color}} for color in colors]


def build_combined_search_query(
    text_query: dict[str, Any] | None,
    colors: list[str],
) -> dict[str, Any]:
    filters = build_color_identity_filters(colors)

    if text_query and filters:
        return {"bool": {"must": [text_query], "filter": filters}}
    if text_query:
        return text_query
    if filters:
        return {"bool": {"filter": filters}}
    return {"match_all": {}}


def format_color_identity_label(colors: list[str]) -> str:
    if not colors:
        return ""
    if colors == [COLORLESS_CODE]:
        return "Colorless"
    return "".join(colors)


def colors_to_param(colors: list[str]) -> str:
    return ",".join(colors)


def search_template_context(
    query_text: str,
    colors: list[str],
    cards: list[dict[str, Any]],
    total: int,
    pagination: Pagination,
    search_type: str,
) -> dict[str, Any]:
    pagination_args: dict[str, str] = {"type": search_type}
    if query_text:
        pagination_args["q"] = query_text
    if colors:
        pagination_args["colors"] = colors_to_param(colors)

    _, search_type_label = SEARCH_TYPES[search_type]

    return {
        "query": query_text,
        "colors": colors,
        "colors_param": colors_to_param(colors),
        "color_label": format_color_identity_label(colors),
        "cards": cards,
        "total": total,
        "pagination": pagination,
        "pagination_args": pagination_args,
        "search_type": search_type,
        "search_type_label": search_type_label,
        "search_types": SEARCH_TYPES,
        "mgt_colors": MTG_COLORS,
        "colorless_code": COLORLESS_CODE,
    }


def run_filtered_search(
    es: Any,
    index_name: str,
    text_field: str,
    query_text: str,
    colors: list[str],
    page: int,
) -> tuple[list[dict[str, Any]], int]:
    text_query = {"match": {text_field: query_text}} if query_text else None
    es_query = build_combined_search_query(text_query, colors)
    return search_cards(es, index_name, es_query, page=page, per_page=PAGE_SIZE)


def search_cards(
    es: Any,
    index: str,
    query: dict[str, Any],
    page: int = 1,
    per_page: int = PAGE_SIZE,
    sort: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    offset = (page - 1) * per_page
    kwargs: dict[str, Any] = {
        "index": index,
        "query": query,
        "from_": offset,
        "size": per_page,
        "track_total_hits": True,
    }
    if sort:
        kwargs["sort"] = sort

    response = es.search(**kwargs)
    hits = response["hits"]["hits"]
    total = response["hits"]["total"]["value"]
    return [hit["_source"] for hit in hits], total


def get_top_expensive_cards(es: Any, index: str, limit: int = DEFAULT_TOP_EXPENSIVE) -> list[dict[str, Any]]:
    response = es.search(
        index=index,
        query=USD_PRICE_QUERY,
        sort=[USD_PRICE_SORT],
        size=limit,
    )
    return [hit["_source"] for hit in response["hits"]["hits"]]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/sets")
def sets_list():
    es, index_name = get_elasticsearch()

    response = es.search(
        index=index_name,
        size=0,
        aggs={
            "sets": {
                "terms": {"field": "set", "size": 10000, "order": {"_key": "asc"}},
                "aggs": {
                    "sample": {
                        "top_hits": {"size": 1, "_source": ["set_name"]},
                    },
                },
            }
        },
    )

    sets = []
    for bucket in response["aggregations"]["sets"]["buckets"]:
        hits = bucket["sample"]["hits"]["hits"]
        set_name = hits[0]["_source"].get("set_name", bucket["key"].upper()) if hits else bucket["key"].upper()
        sets.append(
            {
                "code": bucket["key"],
                "name": set_name,
                "count": bucket["doc_count"],
            }
        )

    return render_template("sets.html", sets=sets)


@app.route("/sets/<set_code>")
def set_cards(set_code: str):
    es, index_name = get_elasticsearch()
    page = parse_page()

    cards, total = search_cards(
        es,
        index_name,
        {"term": {"set": set_code.lower()}},
        page=page,
        per_page=PAGE_SIZE,
        sort=[{"collector_number.keyword": {"order": "asc", "missing": "_last"}}],
    )

    if total == 0:
        abort(404, description=f"Set '{set_code}' not found")

    set_name = cards[0].get("set_name", set_code.upper()) if cards else set_code.upper()
    if not cards and page > 1:
        abort(404, description=f"Page {page} not found")

    pagination = Pagination(page=page, per_page=PAGE_SIZE, total=total)

    return render_template(
        "set_cards.html",
        set_code=set_code.lower(),
        set_name=set_name,
        cards=cards,
        total=total,
        pagination=pagination,
    )


@app.route("/search")
def search_cards_page():
    query_text = request.args.get("q", "").strip()
    colors = parse_color_identity()
    search_type = parse_search_type()
    page = parse_page()
    cards: list[dict[str, Any]] = []
    total = 0
    pagination = Pagination(page=page, per_page=PAGE_SIZE, total=0)

    if query_text or colors:
        es, index_name = get_elasticsearch()
        text_field, _ = SEARCH_TYPES[search_type]
        cards, total = run_filtered_search(
            es, index_name, text_field, query_text, colors, page
        )
        pagination = Pagination(page=page, per_page=PAGE_SIZE, total=total)

    return render_template(
        "search.html",
        **search_template_context(
            query_text, colors, cards, total, pagination, search_type
        ),
    )


@app.route("/search/name")
def search_by_name():
    args = request.args.to_dict()
    args["type"] = "name"
    return redirect(url_for("search_cards_page", **args))


@app.route("/search/oracle")
def search_by_oracle():
    args = request.args.to_dict()
    args["type"] = "oracle"
    return redirect(url_for("search_cards_page", **args))


@app.route("/deck")
def deck_page():
    return render_template("deck.html")


@app.route("/top/expensive")
def top_expensive():
    es, index_name = get_elasticsearch()
    limit = parse_expensive_limit()
    cards = get_top_expensive_cards(es, index_name, limit=limit)

    return render_template(
        "top_expensive.html",
        cards=cards,
        total=len(cards),
        limit=limit,
        limit_options=TOP_EXPENSIVE_OPTIONS,
    )


@app.route("/cards/<card_id>")
def card_detail(card_id: str):
    es, index_name = get_elasticsearch()
    card = get_card_by_id(es, index_name, card_id)
    if not card:
        abort(404, description=f"Card '{card_id}' not found")

    back_url = request.args.get("back")
    back_label = request.args.get("back_label")
    if not back_url and card.get("set"):
        back_url = url_for("set_cards", set_code=card["set"])
        back_label = card.get("set_name") or card["set"].upper()

    return render_template(
        "card_detail.html",
        card=card,
        back_url=back_url,
        back_label=back_label,
    )


@app.template_filter("card_image")
def card_image_filter(card: dict[str, Any]) -> str | None:
    return card_image_uri(card)


@app.template_filter("format_datetime")
def format_datetime_filter(value: str | None) -> str:
    if not value:
        return ""
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return str(value)


if __name__ == "__main__":
    host = os.getenv("WEB_HOST", "127.0.0.1")
    port = int(os.getenv("WEB_PORT", "5000"))
    debug = os.getenv("WEB_DEBUG", "False").lower() in ("true", "1", "yes")
    app.run(host=host, port=port, debug=debug)
