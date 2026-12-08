"""YCS Ask Valkey key builders."""


def cancel_flag_key(turn_id: int) -> str:
    return f"coelhonexus:ycs:ask:cancel:{turn_id}"


def active_turn_lock_key(turn_id: int) -> str:
    return f"coelhonexus:ycs:ask:active:{turn_id}"
