"""Requests to other sites. They only ever go over https, even when a site sends us on to another address."""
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


def urlopen(request, timeout):
    if not secure(request.full_url):
        raise urllib.error.URLError("only https addresses are used")
    return opener.open(request, timeout=timeout)
