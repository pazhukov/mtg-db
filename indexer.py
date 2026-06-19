#!/usr/bin/env python3
"""Load Magic: The Gathering cards from Scryfall into Elasticsearch."""

from __future__ import annotations

import codecs
import gzip
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, BinaryIO, Iterator, Optional

import requests
from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk
from tenacity import retry, stop_after_attempt, wait_exponential

SCRYFALL_BULK_DATA_URL = "https://api.scryfall.com/bulk-data"
DEFAULT_CARDS_TYPE = "default_cards"
FACE_DELIMITER = " // "
COMBINE_FIELDS = ("name", "mana_cost", "type_line", "oracle_text")
OPTIONAL_COMBINE_FIELDS = ("power", "toughness", "loyalty")
SKIP_MULTIFACE_LAYOUTS = frozenset({"adventure"})

INDEX_MAPPING = {
    "mappings": {
        "properties": {
            "id": {"type": "keyword"},
            "oracle_id": {"type": "keyword"},
            "name": {
                "type": "text",
                "fields": {"keyword": {"type": "keyword"}},
            },
            "mana_cost": {"type": "keyword"},
            "type_line": {"type": "text"},
            "oracle_text": {"type": "text"},
            "power": {"type": "keyword"},
            "toughness": {"type": "keyword"},
            "loyalty": {"type": "keyword"},
            "cmc": {"type": "float"},
            "colors": {"type": "keyword"},
            "color_identity": {"type": "keyword"},
            "keywords": {"type": "keyword"},
            "set": {"type": "keyword"},
            "set_name": {"type": "text"},
            "rarity": {"type": "keyword"},
            "layout": {"type": "keyword"},
            "artist": {"type": "text"},
            "flavor_text": {"type": "text"},
            "is_multiface": {"type": "boolean"},
            "last_loaded_at": {"type": "date"},
            "card_faces": {
                "type": "nested",
                "properties": {
                    "name": {"type": "text"},
                    "mana_cost": {"type": "keyword"},
                    "type_line": {"type": "text"},
                    "oracle_text": {"type": "text"},
                    "power": {"type": "keyword"},
                    "toughness": {"type": "keyword"},
                    "loyalty": {"type": "keyword"},
                },
            },
            "prices": {
                "properties": {
                    "usd": {"type": "keyword"},
                    "usd_foil": {"type": "keyword"},
                    "eur": {"type": "keyword"},
                }
            },
            "adventure": {
                "type": "object",
                "properties": {
                    "id": {"type": "keyword"},
                    "name": {"type": "text"},
                    "mana_cost": {"type": "keyword"},
                    "type_line": {"type": "text"},
                    "oracle_text": {"type": "text"},
                },
            },
            "all_parts": {
                "type": "nested",
                "properties": {
                    "id": {"type": "keyword"},
                    "name": {"type": "text"},
                    "uri": {"type": "keyword"},
                    "component": {"type": "keyword"},
                },
            },
        }
    }
}


@dataclass
class Stats:
    total_processed: int = 0
    singleface_count: int = 0
    multiface_count: int = 0
    errors_count: int = 0
    batches_successful: int = 0
    batches_failed: int = 0
    indexed_count: int = 0


@dataclass
class Config:
    elasticsearch_hosts: list[str]
    elasticsearch_index: str
    elasticsearch_username: Optional[str] = None
    elasticsearch_password: Optional[str] = None
    elasticsearch_use_ssl: bool = False
    elasticsearch_verify_certs: bool = True
    elasticsearch_ca_certs: Optional[str] = None
    scryfall_download_timeout: int = 600
    scryfall_max_retries: int = 3
    batch_size: int = 1000
    max_retries: int = 3
    log_level: str = "INFO"
    json_file: Optional[str] = None
    clear_index: bool = True
    document_id_field: str = "id"


def load_config() -> Config:
    load_dotenv()

    hosts_raw = os.getenv("ELASTICSEARCH_HOSTS")
    if not hosts_raw:
        raise ValueError("ELASTICSEARCH_HOSTS is required")

    index_name = os.getenv("ELASTICSEARCH_INDEX")
    if not index_name:
        raise ValueError("ELASTICSEARCH_INDEX is required")

    return Config(
        elasticsearch_hosts=[h.strip() for h in hosts_raw.split(",") if h.strip()],
        elasticsearch_index=index_name,
        elasticsearch_username=os.getenv("ELASTICSEARCH_USERNAME"),
        elasticsearch_password=os.getenv("ELASTICSEARCH_PASSWORD"),
        elasticsearch_use_ssl=os.getenv("ELASTICSEARCH_USE_SSL", "False").lower()
        in ("true", "1", "yes"),
        elasticsearch_verify_certs=os.getenv("ELASTICSEARCH_VERIFY_CERTS", "True").lower()
        in ("true", "1", "yes"),
        elasticsearch_ca_certs=os.getenv("ELASTICSEARCH_CA_CERTS"),
        scryfall_download_timeout=int(os.getenv("SCRYFALL_DOWNLOAD_TIMEOUT", "600")),
        scryfall_max_retries=int(os.getenv("SCRYFALL_MAX_RETRIES", "3")),
        batch_size=int(os.getenv("BATCH_SIZE", "1000")),
        max_retries=int(os.getenv("MAX_RETRIES", "3")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        json_file=os.getenv("JSON_FILE") or None,
        clear_index=os.getenv("CLEAR_INDEX", "True").lower() in ("true", "1", "yes"),
        document_id_field=_parse_document_id_field(os.getenv("DOCUMENT_ID", "id")),
    )


def _parse_document_id_field(value: str) -> str:
    field = value.strip().lower()
    if field not in ("id", "oracle_id"):
        raise ValueError('DOCUMENT_ID must be "id" or "oracle_id"')
    return field


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def combine_face_field(faces: list[dict[str, Any]], field_name: str) -> Optional[str]:
    """Join face field values with delimiter; omit null/missing values."""
    values: list[str] = []
    for face in faces:
        if field_name not in face:
            continue
        value = face[field_name]
        if value is None:
            continue
        values.append(str(value))
    return FACE_DELIMITER.join(values) if values else None


def process_card(card: dict[str, Any]) -> dict[str, Any]:
    """Transform multiface cards; add is_multiface flag to all cards."""
    card_faces = card.get("card_faces")
    layout = card.get("layout", "")
    is_multiface = bool(card_faces) and layout not in SKIP_MULTIFACE_LAYOUTS

    if is_multiface:
        doc = dict(card)
        doc["is_multiface"] = True

        for field_name in COMBINE_FIELDS:
            doc[field_name] = combine_face_field(card_faces, field_name)

        for field_name in OPTIONAL_COMBINE_FIELDS:
            if any(field_name in face for face in card_faces):
                doc[field_name] = combine_face_field(card_faces, field_name)

        return doc

    doc = dict(card)
    doc["is_multiface"] = False
    return doc


def get_document_id(card: dict[str, Any], document_id_field: str = "id") -> str:
    if document_id_field == "oracle_id":
        doc_id = card.get("oracle_id") or card.get("id")
    else:
        doc_id = card.get("id")

    if not doc_id:
        raise ValueError(f"Card missing document id ({document_id_field}): {card.get('name', 'unknown')}")
    return str(doc_id)


def normalize_elasticsearch_hosts(hosts: list[str], use_ssl: bool) -> list[str]:
    normalized: list[str] = []
    for host in hosts:
        if host.startswith(("http://", "https://")):
            normalized.append(host)
        elif use_ssl:
            normalized.append(f"https://{host}")
        else:
            normalized.append(f"http://{host}")
    return normalized


def create_elasticsearch_client(config: Config) -> Elasticsearch:
    hosts = normalize_elasticsearch_hosts(
        config.elasticsearch_hosts,
        config.elasticsearch_use_ssl,
    )

    kwargs: dict[str, Any] = {
        "hosts": hosts,
        "verify_certs": config.elasticsearch_verify_certs,
    }

    if config.elasticsearch_ca_certs:
        kwargs["ca_certs"] = config.elasticsearch_ca_certs

    if config.elasticsearch_username and config.elasticsearch_password:
        kwargs["basic_auth"] = (
            config.elasticsearch_username,
            config.elasticsearch_password,
        )

    return Elasticsearch(**kwargs)


def ensure_index(es: Elasticsearch, index_name: str) -> None:
    if es.indices.exists(index=index_name):
        return
    es.indices.create(index=index_name, mappings=INDEX_MAPPING["mappings"])
    logging.info("Created index %s with mapping", index_name)


def reset_index(es: Elasticsearch, index_name: str) -> None:
    if es.indices.exists(index=index_name):
        es.indices.delete(index=index_name)
        logging.info("Deleted index %s", index_name)
    es.indices.create(index=index_name, mappings=INDEX_MAPPING["mappings"])
    logging.info("Created index %s with mapping", index_name)


def open_binary_stream(path: str) -> BinaryIO:
    if path.endswith(".gz"):
        return gzip.open(path, "rb")  # type: ignore[return-value]
    return open(path, "rb")


def stream_cards_from_file(path: str) -> Iterator[dict[str, Any]]:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"JSON file not found: {path}")

    logging.info("Loading cards from file: %s", path)
    with open_binary_stream(path) as stream:
        yield from iter_json_array(stream)


def iter_json_array(stream: BinaryIO, chunk_size: int = 65536) -> Iterator[dict[str, Any]]:
    """Stream-parse a JSON array without loading the entire file into memory."""
    json_decoder = json.JSONDecoder()
    utf8_decoder = codecs.getincrementaldecoder("utf-8")()
    buffer = ""

    while True:
        chunk = stream.read(chunk_size)
        if chunk:
            buffer += utf8_decoder.decode(chunk)
        else:
            buffer += utf8_decoder.decode(b"", final=True)
            buffer = buffer.lstrip()
            if buffer and not buffer.startswith("]"):
                try:
                    obj, _ = json_decoder.raw_decode(buffer)
                    if isinstance(obj, dict):
                        yield obj
                except json.JSONDecodeError as exc:
                    raise ValueError("Incomplete JSON at end of stream") from exc
            break

        while True:
            buffer = buffer.lstrip()
            if not buffer:
                break
            if buffer[0] == "[":
                buffer = buffer[1:].lstrip()
                continue
            if buffer[0] == ",":
                buffer = buffer[1:].lstrip()
                continue
            if buffer[0] == "]":
                return

            try:
                obj, idx = json_decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                break

            if isinstance(obj, dict):
                yield obj
            buffer = buffer[idx:]


class ScryfallClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "mtg-db-indexer/1.0"})

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        max_attempts = self.config.scryfall_max_retries
        last_response: Optional[requests.Response] = None

        for attempt in range(1, max_attempts + 1):
            try:
                response = self.session.request(method, url, **kwargs)
                last_response = response

                if response.status_code == 429:
                    logging.warning(
                        "Scryfall rate limit hit, waiting 60s (attempt %d/%d)",
                        attempt,
                        max_attempts,
                    )
                    if attempt < max_attempts:
                        time.sleep(60)
                        continue
                    response.raise_for_status()

                response.raise_for_status()
                return response
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                if attempt >= max_attempts:
                    raise
                delay = 2 ** (attempt - 1)
                logging.warning(
                    "Network error, retrying in %ds (attempt %d/%d): %s",
                    delay,
                    attempt,
                    max_attempts,
                    exc,
                )
                time.sleep(delay)

        if last_response is not None:
            last_response.raise_for_status()
        raise requests.exceptions.RequestException("Request failed after retries")

    def get_default_cards_download_uri(self) -> tuple[str, str, int]:
        response = self._request_with_retry("GET", SCRYFALL_BULK_DATA_URL, timeout=30)
        bulk_items = response.json().get("data", [])

        for item in bulk_items:
            if item.get("type") == DEFAULT_CARDS_TYPE:
                return (
                    item["download_uri"],
                    item.get("name", "Default Cards"),
                    item.get("size", 0),
                )

        raise ValueError(f'Bulk data type "{DEFAULT_CARDS_TYPE}" not found')

    def stream_cards(self, download_uri: str) -> Iterator[dict[str, Any]]:
        response = self._request_with_retry(
            "GET",
            download_uri,
            stream=True,
            timeout=self.config.scryfall_download_timeout,
        )

        raw_stream = response.raw
        raw_stream.decode_content = True

        if download_uri.endswith(".gz"):
            stream: BinaryIO = gzip.GzipFile(fileobj=raw_stream)  # type: ignore[assignment]
        else:
            stream = raw_stream  # type: ignore[assignment]

        yield from iter_json_array(stream)


def get_card_source(config: Config, scryfall: ScryfallClient) -> Iterator[dict[str, Any]]:
    if config.json_file:
        return stream_cards_from_file(config.json_file)

    download_uri, bulk_name, bulk_size = scryfall.get_default_cards_download_uri()
    logging.info("Found bulk data: %s (%d bytes)", bulk_name, bulk_size)
    logging.info("Downloading from: %s", download_uri)
    return scryfall.stream_cards(download_uri)


def index_cards(
    es: Elasticsearch,
    config: Config,
    stats: Stats,
    card_source: Iterator[dict[str, Any]],
    loaded_at: str,
) -> None:
    batch: list[dict[str, Any]] = []

    for raw_card in card_source:
        try:
            doc = process_card(raw_card)
            doc["last_loaded_at"] = loaded_at
            batch.append(doc)
            stats.total_processed += 1

            if doc["is_multiface"]:
                stats.multiface_count += 1
            else:
                stats.singleface_count += 1

            logging.debug(
                "Processed card: %s (multiface=%s)",
                doc.get("name"),
                doc["is_multiface"],
            )

        except Exception as exc:
            stats.errors_count += 1
            logging.error("Failed to process card, skipping: %s", exc)
            continue

        if len(batch) >= config.batch_size:
            _flush_batch(es, config, stats, batch, final=False)
            batch = []

    if batch:
        _flush_batch(es, config, stats, batch, final=True)


def _flush_batch(
    es: Elasticsearch,
    config: Config,
    stats: Stats,
    batch: list[dict[str, Any]],
    final: bool,
) -> None:
    label = "Final flush" if final else "batch"
    try:
        indexed, batch_errors = bulk_index_batch(
            es,
            config.elasticsearch_index,
            batch,
            config.max_retries,
            config.document_id_field,
        )
        stats.indexed_count += indexed
        stats.errors_count += batch_errors
        stats.batches_successful += 1
        logging.info(
            "Indexed %d documents (batch of %d)%s",
            indexed,
            len(batch),
            f" - {label}" if final else "",
        )
    except Exception as exc:
        stats.batches_failed += 1
        stats.errors_count += len(batch)
        logging.error("Failed to index batch of %d: %s", len(batch), exc)


def bulk_index_batch(
    es: Elasticsearch,
    index_name: str,
    documents: list[dict[str, Any]],
    max_retries: int,
    document_id_field: str = "id",
) -> tuple[int, int]:
    actions = [
        {
            "_index": index_name,
            "_id": get_document_id(doc, document_id_field),
            "_source": doc,
        }
        for doc in documents
    ]

    @retry(
        stop=stop_after_attempt(max_retries),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def _send_bulk() -> tuple[int, int]:
        success, errors = bulk(
            es,
            actions,
            raise_on_error=False,
            raise_on_exception=False,
            request_timeout=120,
        )
        if errors:
            logging.warning("Batch had %d document errors", len(errors))
            return success, len(errors)
        return success, 0

    try:
        return _send_bulk()
    except Exception:
        return 0, len(documents)


def run_indexer() -> int:
    config = load_config()
    setup_logging(config.log_level)
    stats = Stats()

    logging.info("Starting MTG card indexer...")
    logging.info("Document ID field: %s", config.document_id_field)
    if config.document_id_field == "oracle_id":
        logging.info(
            "Using oracle_id deduplicates printings — index will have one doc per unique card"
        )

    es = create_elasticsearch_client(config)
    es_hosts = normalize_elasticsearch_hosts(
        config.elasticsearch_hosts,
        config.elasticsearch_use_ssl,
    )
    if not es.ping():
        logging.error("Failed to connect to Elasticsearch at %s", es_hosts)
        if any(host.startswith("http://") for host in es_hosts):
            logging.error(
                "Plain HTTP was rejected. Elasticsearch 8+ usually requires HTTPS — "
                "set ELASTICSEARCH_HOSTS=https://host:9200 and ELASTICSEARCH_USE_SSL=True"
            )
        return 1

    logging.info("Connected to Elasticsearch: %s", es_hosts[0])

    if config.clear_index:
        reset_index(es, config.elasticsearch_index)
    else:
        ensure_index(es, config.elasticsearch_index)

    scryfall = ScryfallClient(config)
    loaded_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    logging.info("Indexing with last_loaded_at: %s", loaded_at)

    try:
        card_source = get_card_source(config, scryfall)
        index_cards(es, config, stats, card_source, loaded_at)
    except Exception as exc:
        logging.error("Fatal error during download/processing: %s", exc)
        return 1

    logging.info("=" * 50)
    logging.info("Indexing complete!")
    logging.info("Total processed: %d", stats.total_processed)
    logging.info("  - Single-faced cards: %d", stats.singleface_count)
    logging.info("  - Multiface cards: %d", stats.multiface_count)
    logging.info("  - Bulk operations indexed: %d", stats.indexed_count)
    logging.info("  - Batches successful: %d", stats.batches_successful)
    logging.info("  - Batches failed: %d", stats.batches_failed)
    logging.info("Errors: %d", stats.errors_count)

    try:
        es_count = es.count(index=config.elasticsearch_index)["count"]
        logging.info("Elasticsearch documents in index: %d", es_count)
        if es_count != stats.total_processed - stats.errors_count:
            if config.document_id_field == "oracle_id":
                logging.warning(
                    "Document count (%d) is lower than processed cards (%d) because "
                    "oracle_id deduplicates multiple printings into one document.",
                    es_count,
                    stats.total_processed,
                )
            else:
                logging.warning(
                    "Document count (%d) differs from processed cards (%d)",
                    es_count,
                    stats.total_processed,
                )
    except Exception as exc:
        logging.warning("Could not verify index document count: %s", exc)

    logging.info("=" * 50)

    return 0 if stats.batches_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(run_indexer())
