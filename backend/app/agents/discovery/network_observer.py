from playwright.async_api import Page


class NetworkObserver:

    def __init__(self):
        self.requests = []
        self.responses = []
        self.failed_requests = []
        self.websockets = []

        self._seen_requests = set()
        self._seen_responses = set()
        self._seen_websockets = set()

    def attach(self, page: Page):

        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)
        page.on("websocket", self._on_websocket)

    def _on_request(self, request):

        key = (request.method, request.url)

        if key in self._seen_requests:
            return

        self._seen_requests.add(key)

        self.requests.append({
            "url": request.url,
            "method": request.method,
            "resource_type": request.resource_type,
        })

    def _on_response(self, response):

        key = (response.url, response.status)

        if key in self._seen_responses:
            return

        self._seen_responses.add(key)

        self.responses.append({
            "url": response.url,
            "status": response.status,
            "content_type": response.headers.get("content-type"),
        })

    def _on_request_failed(self, request):

        self.failed_requests.append({
            "url": request.url,
            "method": request.method,
            "failure": request.failure,
        })

    def _on_websocket(self, websocket):

        if websocket.url in self._seen_websockets:
            return

        self._seen_websockets.add(websocket.url)

        self.websockets.append({
            "url": websocket.url,
        })

    def get_results(self):

        return {
            "network_requests": self.requests,
            "network_responses": self.responses,
            "failed_requests": self.failed_requests,
            "websocket_connections": self.websockets,
        }