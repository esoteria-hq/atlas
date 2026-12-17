-- Tailscale multi-account enterprise / custom control server state and Trusted Private CA certificates.
CREATE TABLE IF NOT EXISTS tailscale_accounts (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    control_url TEXT NOT NULL DEFAULT 'https://controlplane.tailscale.com',
    magic_dns_suffix TEXT NOT NULL DEFAULT '',
    split_dns_domains TEXT NOT NULL DEFAULT '[]',
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'disconnected',
    devices_json TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS trusted_ca_certs (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    subject_cn TEXT NOT NULL,
    issuer_cn TEXT NOT NULL,
    sha256_fingerprint TEXT NOT NULL UNIQUE,
    not_before TEXT NOT NULL,
    not_after TEXT NOT NULL,
    pem TEXT NOT NULL,
    created_at REAL NOT NULL
);
