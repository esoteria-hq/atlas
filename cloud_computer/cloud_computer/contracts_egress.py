"""Wire contracts for host-side terminal egress allowlists and proxy credentials."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from cloud_computer.contracts_base import Contract
from cloud_computer.egress_proxy import ProxyCredential, normalize_host_pattern


def _checked_allowlist(hosts: list[str] | None) -> list[str] | None:
    if hosts is None:
        return None
    return [normalize_host_pattern(rule) for rule in hosts]


type EgressAllowlist = Annotated[
    list[str] | None, Field(max_length=256), AfterValidator(_checked_allowlist)
]


class ProxyCredentialSpec(Contract):
    """A host-held credential injected outside the sandbox by `EgressProxy`."""

    name: str = Field(min_length=1, max_length=128)
    host: str = Field(min_length=1, max_length=253)
    secret_value: str = Field(min_length=1, max_length=32 * 1024, repr=False)
    header_name: str = Field(default="Authorization", min_length=1, max_length=128)
    header_prefix: str = Field(default="Bearer ", max_length=128)
    scheme: Literal["http", "https"] = "https"
    port: int | None = Field(default=None, ge=1, le=65535)
    path_prefix: str = Field(default="/", min_length=1, max_length=1024)

    @model_validator(mode="after")
    def _validate_credential(self) -> ProxyCredentialSpec:
        self.to_credential()
        return self

    def to_credential(self) -> ProxyCredential:
        return ProxyCredential(
            name=self.name,
            host=self.host,
            secret_value=self.secret_value,
            header_name=self.header_name,
            header_prefix=self.header_prefix,
            scheme=self.scheme,
            port=self.port,
            path_prefix=self.path_prefix,
        )


def _checked_proxy_credentials(
    credentials: list[ProxyCredentialSpec],
) -> list[ProxyCredentialSpec]:
    seen: set[str] = set()
    for spec in credentials:
        if spec.name in seen:
            raise ValueError(f"Duplicate proxy credential name: {spec.name}")
        seen.add(spec.name)
    return credentials


type ProxyCredentialList = Annotated[
    list[ProxyCredentialSpec], Field(max_length=100), AfterValidator(_checked_proxy_credentials)
]
