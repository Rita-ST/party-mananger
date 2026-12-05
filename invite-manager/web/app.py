"""The website (FastAPI).

How a web request works:
  browser --GET /rsvp/abc?token=xyz--> server --HTML page--> browser
  guest fills the form, clicks Send
  browser --POST /rsvp/abc (form data)--> server saves --redirect--> GET page

LESSON (Post/Redirect/Get): after a POST we REDIRECT to the GET page.
Otherwise pressing F5 would send the form again ("resubmit form?").
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from invites import Diet, Invitation, RsvpStatus

from .ratelimit import RateLimiter
from .store import EventStore

HERE = Path(__file__).parent

# Jinja2 = HTML templates with {{ placeholders }}.
# SECURITY: autoescape is ON, so {{ guest.name }} is escaped automatically.
# A name like <script>... shows as text and never runs (XSS protection).
templates = Jinja2Templates(directory=HERE / "templates")

# LESSON (security headers): extra instructions for the browser.
SECURITY_HEADERS = {
    # Only load scripts/styles/images from OUR site. Even if someone sneaks
    # HTML in, the browser refuses to run scripts from elsewhere.
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; "
                                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
    # Don't send our URL (which contains the secret token!) to other sites.
    "Referrer-Policy": "no-referrer",
    # Don't let other sites put our page in an invisible frame (clickjacking).
    "X-Frame-Options": "DENY",
    # Trust our Content-Type, don't guess it.
    "X-Content-Type-Options": "nosniff",
}


def create_app(store: EventStore, limiter: RateLimiter | None = None) -> FastAPI:
    """App factory: tests can create an app with their own store."""
    app = FastAPI(docs_url=None, redoc_url=None)  # no public API docs page
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    limiter = limiter or RateLimiter()

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        # Middleware runs for EVERY request, before and after the route.
        if request.url.path.startswith("/rsvp"):
            ip = request.client.host if request.client else "unknown"
            if not limiter.allow(ip):
                return HTMLResponse("Too many requests, try again in a minute.", 429)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/rsvp"):
            # personal data: browsers/proxies must not keep a copy
            response.headers["Cache-Control"] = "no-store"
        return response

    def not_found(request: Request) -> HTMLResponse:
        # One boring page for every bad link. No hints for attackers.
        return templates.TemplateResponse(request, "error.html", {}, status_code=404)

    def render_form(request, event, invitation, token, error=None, saved=False, status_code=200):
        return templates.TemplateResponse(request, "rsvp.html", {
            "event": event, "inv": invitation, "token": token,
            "diets": [d for d in Diet if d is not Diet.STANDARD],
            "error": error, "saved": saved,
        }, status_code=status_code)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return templates.TemplateResponse(request, "home.html", {})

    @app.get("/rsvp/{invitation_id}", response_class=HTMLResponse)
    def rsvp_page(request: Request, invitation_id: str, token: str = "", saved: int = 0):
        event = store.find_by_invitation(invitation_id)
        try:
            invitation = event.get_invitation(invitation_id, token) if event else None
        except PermissionError:
            invitation = None
        if invitation is None:
            return not_found(request)
        return render_form(request, event, invitation, token, saved=bool(saved))

    @app.post("/rsvp/{invitation_id}", response_class=HTMLResponse)
    async def rsvp_submit(request: Request, invitation_id: str,
                          token: str = Form(""), status: str = Form(""),
                          party_size: int = Form(1), note: str = Form("")):
        event = store.find_by_invitation(invitation_id)
        try:
            invitation = event.get_invitation(invitation_id, token) if event else None
        except PermissionError:
            invitation = None
        if invitation is None:
            return not_found(request)

        # LESSON: the browser JavaScript checks the form too, but that's only
        # for comfort. Anyone can skip JS and send anything, so the SERVER
        # must check everything again. Never trust the client.
        form = await request.form()
        try:
            rsvp_status = RsvpStatus(status)
            diets: list[Diet] = []
            for diet in Diet:
                if diet is Diet.STANDARD:
                    continue
                count = int(form.get(f"diet_{diet.value}", 0) or 0)
                if not 0 <= count <= Invitation.MAX_PARTY_SIZE:
                    raise ValueError("Invalid diet count")
                diets += [diet] * count
            event.respond(invitation_id, token, rsvp_status, party_size, diets, note)
        except ValueError as err:
            return render_form(request, event, invitation, token, error=str(err), status_code=400)

        url = request.url_for("rsvp_page", invitation_id=invitation_id).include_query_params(
            token=token, saved=1)
        return RedirectResponse(str(url), status_code=303)

    return app

