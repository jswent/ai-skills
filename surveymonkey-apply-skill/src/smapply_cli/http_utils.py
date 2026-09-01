"""HTTP primitives that never forward credentials through redirects."""

import urllib.request


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Redirects become HTTPError responses. Callers can inspect them but
        # must never forward Authorization, refresh tokens, or client secrets
        # to a Location chosen by a remote response.
        return None


_STRICT_OPENER = urllib.request.build_opener(NoRedirectHandler())


def strict_urlopen(request, timeout):
    return _STRICT_OPENER.open(request, timeout=timeout)
