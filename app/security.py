from hmac import compare_digest


def is_valid_api_key(request_api_key: str, expected_api_key: str) -> bool:
    return bool(expected_api_key) and compare_digest(request_api_key, expected_api_key)
