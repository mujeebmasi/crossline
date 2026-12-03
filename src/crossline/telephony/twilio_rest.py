"""The small part of Twilio's REST API we need: place a call and end a call.

Docs: https://www.twilio.com/docs/voice/api/call-resource
Auth is HTTP Basic with the Account SID and Auth Token.
"""

import httpx

API = "https://api.twilio.com/2010-04-01"


class TwilioError(Exception):
    pass


class TwilioClient:
    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        base_url: str = API,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.account_sid = account_sid
        self._http = httpx.AsyncClient(
            base_url=f"{base_url}/Accounts/{account_sid}",
            auth=(account_sid, auth_token),
            timeout=15.0,
            transport=transport,
        )

    async def _post(self, path: str, form: dict) -> dict:
        response = await self._http.post(path, data=form)
        if response.status_code >= 300:
            try:
                message = response.json().get("message", response.text)
            except ValueError:
                message = response.text
            raise TwilioError(f"Twilio {response.status_code}: {message}")
        return response.json()

    async def create_call(
        self,
        to: str,
        from_: str,
        twiml: str,
        status_callback: str | None = None,
        timeout_s: int | None = None,
        record: bool = False,
        time_limit_s: int | None = None,
    ) -> str:
        """Place an outbound call that runs `twiml` when answered. Returns the call SID.

        `status_callback`: Twilio POSTs the call's final status (completed, busy,
        no-answer, failed, canceled) there. `timeout_s`: stop ringing after this long.
        `record`: Twilio records the call on two channels (each direction separately).
        `time_limit_s`: Twilio hangs up after this long (keeps test calls cheap).
        """
        form = {"To": to, "From": from_, "Twiml": twiml}
        if status_callback:
            form |= {"StatusCallback": status_callback, "StatusCallbackMethod": "POST"}
        if timeout_s:
            form["Timeout"] = str(timeout_s)
        if record:
            form |= {"Record": "true", "RecordingChannels": "dual", "RecordingTrack": "both"}
        if time_limit_s:
            form["TimeLimit"] = str(time_limit_s)
        body = await self._post("/Calls.json", form)
        return body["sid"]

    async def hang_up(self, call_sid: str) -> None:
        await self._post(f"/Calls/{call_sid}.json", {"Status": "completed"})

    async def end_call(self, call_sid: str) -> None:
        """End a call whatever its state: "completed" hangs up an answered call and
        "canceled" stops a ringing one. Both are sent, because Twilio can answer
        "canceled" with 200 for an answered call and leave it open (seen on a real
        call). Refusals are fine: the call is already over."""
        for status in ("completed", "canceled"):
            try:
                await self._post(f"/Calls/{call_sid}.json", {"Status": status})
            except TwilioError:
                pass

    async def aclose(self) -> None:
        await self._http.aclose()
