import json
from urllib.parse import parse_qs, urlparse

import pytest

from geopy import exc
from geopy.adapters import AdapterHTTPError, BaseSyncAdapter
from geopy.geocoders import Mollusk
from geopy.point import Point
from test.geocoders.util import BaseTestGeocoder, env

# Answers below use the service's invented sample data (state "ZZ"),
# which is what a test key (mgk_test_...) answers with.
SAMPLE_OK = {
    "request_id": "0123456789abcdef01234568",
    "result": {
        "code": "OK",
        "accuracy": "rooftop",
        "lat": 30.000203,
        "lon": -139.998951,
        "confidence": 0.85,
        "county_fips": "99001",
        "address": {
            "house_number": "10",
            "street": "Main St",
            "city": "Springfield",
            "state": "ZZ",
            "zip": "00001",
            "formatted": "10 Main St, Springfield, ZZ 00001",
        },
        "corrections": [],
    },
    "data_version": "2026m12d",
    "code_version": "0.1.0",
    "attribution": ["Public parcel, building footprint and address data"],
}

SAMPLE_AMBIGUOUS = {
    "request_id": "0123456789abcdef01234569",
    "result": {
        "code": "AMBIGUOUS",
        "confidence": 0,
        "notes": ["statewide_search"],
        "candidates": [
            {
                "candidate_id": "c1.ZZ.99001.main_20st.10.00001",
                "county_fips": "99001",
                "accuracy": "parcel",
                "address": {"formatted": "10 Main St, Springfield, ZZ 00001"},
            },
        ],
    },
    "data_version": "2026m12d",
    "code_version": "0.1.0",
    "attribution": ["Public parcel, building footprint and address data"],
}

SAMPLE_NO_MATCH = {
    "request_id": "0123456789abcdef0123456a",
    "result": {"code": "NO_MATCH", "confidence": 0},
    "data_version": "2026m12d",
    "code_version": "0.1.0",
    "attribution": ["Public parcel, building footprint and address data"],
}


def _error(status, code, headers=None):
    body = {"error": {"code": code, "message": "a message",
                      "request_id": "0123456789abcdef0123456b"}}
    return AdapterHTTPError(
        "Non-successful status code %s" % status,
        status_code=status,
        headers=headers or {},
        text=json.dumps(body),
    )


class FakeAdapter(BaseSyncAdapter):
    """Answers every request with ``FakeAdapter.response`` (a dict to
    return, or an exception to raise) and records the request."""

    response = None
    requests = []

    def __init__(self, *, proxies, ssl_context):
        super().__init__(proxies=proxies, ssl_context=ssl_context)

    def get_json(self, url, *, timeout, headers):
        type(self).requests.append((url, headers))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def get_text(self, url, *, timeout, headers):  # pragma: no cover
        raise NotImplementedError


class TestUnitMollusk:
    dummy_api_key = "mgk_test_dummy"

    @pytest.fixture(autouse=True)
    def reset_fake(self):
        FakeAdapter.response = None
        FakeAdapter.requests = []

    def make(self, response, **kwargs):
        FakeAdapter.response = response
        return Mollusk(
            api_key=self.dummy_api_key, adapter_factory=FakeAdapter, **kwargs
        )

    def last_request(self):
        url, headers = FakeAdapter.requests[-1]
        parsed = urlparse(url)
        return parsed, parse_qs(parsed.query), headers

    def test_user_agent_custom(self):
        geocoder = Mollusk(api_key=self.dummy_api_key,
                           user_agent="my_user_agent/1.0")
        assert geocoder.headers["User-Agent"] == "my_user_agent/1.0"

    def test_geocode_string(self):
        location = self.make(SAMPLE_OK).geocode("10 Main, Springfield, ZZ 00002")
        assert location.address == "10 Main St, Springfield, ZZ 00001"
        assert location.latitude == pytest.approx(30.000203)
        assert location.longitude == pytest.approx(-139.998951)
        assert location.raw["result"]["accuracy"] == "rooftop"
        assert location.raw["attribution"]

        parsed, params, headers = self.last_request()
        assert parsed.scheme == "https"
        assert parsed.netloc == "geocoder.mollusk.io"
        assert parsed.path == "/v1/geocode"
        assert params == {"address": ["10 Main, Springfield, ZZ 00002"]}
        assert headers["Authorization"] == "Bearer mgk_test_dummy"
        assert self.dummy_api_key not in parsed.query

    def test_geocode_structured(self):
        self.make(SAMPLE_OK).geocode({
            "street": "10 Main St",
            "city": "Springfield",
            "state": "ZZ",
            "zip": "",
            "unknown": "dropped",
        })
        _, params, _ = self.last_request()
        assert params == {
            "street": ["10 Main St"], "city": ["Springfield"], "state": ["ZZ"],
        }

    def test_geocode_exactly_one_false(self):
        locations = self.make(SAMPLE_OK).geocode("10 Main St", exactly_one=False)
        assert len(locations) == 1
        assert locations[0].address == "10 Main St, Springfield, ZZ 00001"

    @pytest.mark.parametrize("page", [SAMPLE_AMBIGUOUS, SAMPLE_NO_MATCH])
    def test_geocode_no_point(self, page):
        assert self.make(page).geocode("10 Main St, ZZ") is None
        assert self.make(page).geocode("10 Main St, ZZ", exactly_one=False) is None

    def test_reverse(self):
        location = self.make(SAMPLE_OK).reverse(
            Point(30.00018, -139.99896), inside_parcel=True
        )
        assert location.address == "10 Main St, Springfield, ZZ 00001"
        parsed, params, _ = self.last_request()
        assert parsed.path == "/v1/reverse"
        assert float(params["lat"][0]) == pytest.approx(30.00018)
        assert float(params["lon"][0]) == pytest.approx(-139.99896)
        assert params["inside_parcel"] == ["true"]

    def test_reverse_default_has_no_inside_parcel(self):
        self.make(SAMPLE_OK).reverse("30.00018, -139.99896")
        _, params, _ = self.last_request()
        assert "inside_parcel" not in params

    def test_custom_domain(self):
        self.make(SAMPLE_OK, domain="example.test").geocode("10 Main St")
        parsed, _, _ = self.last_request()
        assert parsed.netloc == "example.test"

    @pytest.mark.parametrize(
        "status, code, exc_cls",
        [
            (400, "bad_request", exc.GeocoderQueryError),
            (401, "invalid_key", exc.GeocoderAuthenticationFailure),
            (402, "quota_exceeded", exc.GeocoderQuotaExceeded),
            (403, "key_revoked", exc.GeocoderAuthenticationFailure),
            (413, "request_too_large", exc.GeocoderQueryError),
            (500, "internal", exc.GeocoderServiceError),
            (503, "not_ready", exc.GeocoderUnavailable),
        ],
    )
    def test_errors(self, status, code, exc_cls):
        geocoder = self.make(_error(status, code))
        with pytest.raises(exc_cls) as excinfo:
            geocoder.geocode("10 Main St")
        assert code in str(excinfo.value)
        assert "0123456789abcdef0123456b" in str(excinfo.value)

    def test_quota_is_not_rate_limit(self):
        with pytest.raises(exc.GeocoderQuotaExceeded) as excinfo:
            self.make(_error(402, "quota_exceeded")).geocode("10 Main St")
        assert not isinstance(excinfo.value, exc.GeocoderRateLimited)

    def test_rate_limited(self):
        geocoder = self.make(_error(429, "rate_limited", {"retry-after": "2"}))
        with pytest.raises(exc.GeocoderRateLimited) as excinfo:
            geocoder.reverse((30.0, -140.0))
        assert excinfo.value.retry_after == 2

    def test_error_without_json_body(self):
        error = AdapterHTTPError(
            "Non-successful status code 502",
            status_code=502, headers={}, text="Bad Gateway",
        )
        with pytest.raises(exc.GeocoderServiceError, match="Bad Gateway"):
            self.make(error).geocode("10 Main St")


class TestMollusk(BaseTestGeocoder):

    @classmethod
    def make_geocoder(cls, **kwargs):
        return Mollusk(api_key=env["MOLLUSK_KEY"], **kwargs)

    async def test_geocode(self):
        location = await self.geocode_run(
            {"query": "233 S Wacker Dr, Chicago, IL 60606"},
            {"latitude": 41.8787, "longitude": -87.6360},
        )
        assert "wacker" in location.address.lower()

    async def test_geocode_structured(self):
        await self.geocode_run(
            {"query": {"street": "233 S Wacker Dr", "city": "Chicago",
                       "state": "IL", "zip": "60606"}},
            {"latitude": 41.8787, "longitude": -87.6360},
        )

    async def test_geocode_exactly_one_false(self):
        result = await self.geocode_run(
            {"query": "233 S Wacker Dr, Chicago, IL 60606", "exactly_one": False},
            {"latitude": 41.8787, "longitude": -87.6360},
        )
        assert len(result) == 1

    async def test_geocode_no_result(self):
        await self.geocode_run(
            {"query": "dksajdkjashdkjashdjasghd"},
            {},
            expect_failure=True,
        )

    async def test_reverse(self):
        location = await self.reverse_run(
            {"query": Point(41.8789, -87.6359)},
            {"latitude": 41.8789, "longitude": -87.6359},
        )
        assert "chicago" in location.address.lower()

    async def test_reverse_inside_parcel(self):
        location = await self.reverse_run(
            {"query": Point(41.8789, -87.6359), "inside_parcel": True},
            {"latitude": 41.8789, "longitude": -87.6359},
        )
        assert "wacker" in location.address.lower()

    async def test_invalid_key(self):
        async with self.inject_geocoder(Mollusk(api_key="mgk_live_invalid")):
            with pytest.raises(exc.GeocoderAuthenticationFailure):
                await self.geocode_run(
                    {"query": "233 S Wacker Dr, Chicago, IL 60606"},
                    {},
                    skiptest_on_errors=False,
                )
