"""Requests to other sites. They only ever go over https, even when a site sends us on to another address."""
import contextlib
import http.client
import urllib.error
import urllib.parse
import urllib.request


def secure(url):
    return urllib.parse.urlsplit(url).scheme == "https"


class SecureRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not secure(newurl):
            raise urllib.error.URLError("the site sent Game-Shelf on to an address without encryption")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


opener = urllib.request.build_opener(SecureRedirects)


@contextlib.contextmanager
def urlopen(request, timeout):
    """For "with". Any trouble with the connection is an OSError, also when the answer breaks off while it's being read."""
    if not secure(request.full_url):
        raise urllib.error.URLError("only https addresses are used")
    try:
        with opener.open(request, timeout=timeout) as reply:
            yield reply
    except http.client.HTTPException as e:
        raise urllib.error.URLError(f"the answer broke off or made no sense ({type(e).__name__})") from e
