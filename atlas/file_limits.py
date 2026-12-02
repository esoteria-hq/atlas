"""The limits every supported-file reader keeps, apart from config so the parser process, which
starts for each file read, loads none of config's models (`config.file_reading_settings()`)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FileReadingSettings:
    """Limits shared by every supported-file reader, from config.yaml's file_reading section."""

    input_mb: float = 50.0
    expanded_mb: float = 256.0
    member_mb: float = 64.0
    package_entries: int = 10000
    output_mb: float = 8.0
    timeout_seconds: float = 30.0
    memory_mb: float = 1024.0
