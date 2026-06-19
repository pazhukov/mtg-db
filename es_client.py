"""Shared Elasticsearch client for MTG DB tools."""

from __future__ import annotations

import os
from typing import Any, Optional

from dotenv import load_dotenv
from elasticsearch import Elasticsearch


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


def create_elasticsearch_client(
    hosts: list[str],
    use_ssl: bool = False,
    verify_certs: bool = True,
    ca_certs: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Elasticsearch:
    normalized_hosts = normalize_elasticsearch_hosts(hosts, use_ssl)

    kwargs: dict[str, Any] = {
        "hosts": normalized_hosts,
        "verify_certs": verify_certs,
    }

    if ca_certs:
        kwargs["ca_certs"] = ca_certs

    if username and password:
        kwargs["basic_auth"] = (username, password)

    return Elasticsearch(**kwargs)


def get_elasticsearch() -> tuple[Elasticsearch, str]:
    load_dotenv()

    hosts_raw = os.getenv("ELASTICSEARCH_HOSTS")
    if not hosts_raw:
        raise ValueError("ELASTICSEARCH_HOSTS is required")

    index_name = os.getenv("ELASTICSEARCH_INDEX")
    if not index_name:
        raise ValueError("ELASTICSEARCH_INDEX is required")

    hosts = [h.strip() for h in hosts_raw.split(",") if h.strip()]
    use_ssl = os.getenv("ELASTICSEARCH_USE_SSL", "False").lower() in ("true", "1", "yes")
    verify_certs = os.getenv("ELASTICSEARCH_VERIFY_CERTS", "True").lower() in (
        "true",
        "1",
        "yes",
    )

    client = create_elasticsearch_client(
        hosts=hosts,
        use_ssl=use_ssl,
        verify_certs=verify_certs,
        ca_certs=os.getenv("ELASTICSEARCH_CA_CERTS"),
        username=os.getenv("ELASTICSEARCH_USERNAME"),
        password=os.getenv("ELASTICSEARCH_PASSWORD"),
    )

    return client, index_name
