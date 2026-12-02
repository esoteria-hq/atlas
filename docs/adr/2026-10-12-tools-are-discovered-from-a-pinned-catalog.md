# Discover tools from a pinned catalog

Atlas keeps common tools and three fixed discovery tools in the model's definition array,
while storing the complete permitted concrete schemas in a separate, versioned session catalog.
Unlike adding schemas after each search, this keeps the cached prefix stable across continuation
and restart; the bridge resolves one concrete operation through the existing dispatcher, scope
gates and receipts. Older direct-tool sessions retain their pinned definitions, and current
configuration is checked again before execution.
