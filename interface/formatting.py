from datetime import date


def format_release_date(value: date | None, precision: str | None) -> str:
    if value is None:
        return "date unknown"
    if precision is None:
        return f"{value.year:04d} (precision unknown)"
    lengths = {"year": 4, "month": 7, "day": 10}
    if precision not in lengths:
        raise ValueError(f"Unknown release date precision: {precision}")
    return value.isoformat()[: lengths[precision]]
