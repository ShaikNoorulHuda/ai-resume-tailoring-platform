from slowapi import Limiter
from slowapi.util import get_ipaddr

# get_ipaddr reads X-Forwarded-For / X-Real-IP first, falling back to the
# direct connection address if neither header is present. This app sits
# behind the Next.js route-handler proxies (the browser never talks to the
# backend directly), so keying on the raw connection address (get_remote_address)
# would always resolve to the Next.js server's own address, collapsing the
# per-IP rate limit into one global bucket for the whole platform.
limiter = Limiter(key_func=get_ipaddr)
