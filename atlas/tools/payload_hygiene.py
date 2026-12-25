"""Deterministic payload cleanup for external connector and API JSON responses."""

from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "gbraid",
        "wbraid",
        "dclid",
        "msclkid",
        "yclid",
        "mc_cid",
        "mc_eid",
        "_hsenc",
        "_hsmi",
        "mkt_tok",
        "igshid",
        "vero_id",
        "oly_enc_id",
        "oly_anon_id",
        "ref_src",
        "ref_url",
        "spm",
        "trk",
        "trkcampaign",
        "li_fat_id",
        "s_cid",
        "hsa_acc",
        "hsa_cam",
        "hsa_grp",
        "hsa_ad",
        "hsa_src",
        "hsa_tgt",
        "hsa_kw",
        "hsa_mt",
        "hsa_net",
        "hsa_ver",
    }
)
# Signed URLs embed query parameters in their signature; mutating any parameter breaks them.
_SIGNED_PARAMS = frozenset(
    {
        "x-amz-signature",
        "x-goog-signature",
        "signature",
        "sig",
        "token",
        "access_token",
        "auth",
        "key",
        "api_key",
        "expires",
        "se",
        "sp",
        "sv",
    }
)


def strip_tracking_url(url: str) -> str:
    """Remove marketing tracking parameters from an HTTP(S) URL while preserving signed URLs and
    functional parameters."""
    if "?" not in url or not url.startswith(("http://", "https://")):
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.query:
        return url
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if any(name.lower() in _SIGNED_PARAMS for name, _ in pairs):
        return url
    kept_pairs = [
        (name, value)
        for name, value in pairs
        if not name.lower().startswith("utm_") and name.lower() not in _TRACKING_PARAMS
    ]
    if len(kept_pairs) == len(pairs):
        return url
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(kept_pairs, doseq=True), parts.fragment)
    )


def clean_connector_payload(value: Any, *, preserve_top_keys: bool = True) -> Any:
    """Strip nested nulls, blank strings, empty objects, and URL tracking parameters from external
    connector payloads while preserving top-level keys, positional list cells, empty lists,
    `False`, and `0`."""
    return _clean(value, depth=0, preserve_top_keys=preserve_top_keys)


def _clean(value: Any, *, depth: int, preserve_top_keys: bool) -> Any:
    if isinstance(value, str):
        return strip_tracking_url(value)
    if isinstance(value, dict):
        mapping = cast(dict[Any, Any], value)
        keep_all = depth == 0 and preserve_top_keys
        cleaned: dict[Any, Any] = {}
        for key, item in mapping.items():
            next_item = _clean(item, depth=depth + 1, preserve_top_keys=preserve_top_keys)
            if not keep_all and _is_empty(next_item):
                continue
            cleaned[key] = next_item
        return cleaned
    if isinstance(value, list):
        seq = cast(list[Any], value)
        items: list[Any] = []
        for item in seq:
            if item is None or item == {}:
                continue
            next_item = _clean(item, depth=depth + 1, preserve_top_keys=preserve_top_keys)
            # Keep positional dict cells (e.g. report table cells `{"Value": ""}`) intact so list
            # indices never shift when a cell holds an empty string.
            if isinstance(item, dict) and next_item == {}:
                items.append(
                    {
                        k: strip_tracking_url(v) if isinstance(v, str) else v
                        for k, v in cast(dict[Any, Any], item).items()
                    }
                )
                continue
            items.append(next_item)
        return items
    return value


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, dict):
        return len(cast(dict[Any, Any], value)) == 0
    return False
