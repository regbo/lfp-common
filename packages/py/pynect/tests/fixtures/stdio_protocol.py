"""Python adapters for the shared stdio wire tests."""

from io import BytesIO

from pynect.worker.protocol import ParentEvent, ProtocolWriter, parse_parent_record

__all__ = ["parse_record", "write_records"]


def write_records(marker: str, events: list[dict[str, object]]) -> str:
    output = BytesIO()
    writer = ProtocolWriter(marker.encode("ascii"), output)
    for event in events:
        writer.write(event)
    return output.getvalue().decode()


def parse_record(marker: str, record: str) -> ParentEvent:
    return parse_parent_record(record.encode(), marker.encode("ascii"))
