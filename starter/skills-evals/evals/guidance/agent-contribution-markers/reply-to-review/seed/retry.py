MAX_ATTEMPTS = 3  # the payments API allows 3 calls per invoice per minute


def send_with_retry(send, invoice):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return send(invoice)
        except TimeoutError:
            if attempt == MAX_ATTEMPTS:
                raise
