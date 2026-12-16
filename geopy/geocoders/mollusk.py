import collections.abc
import json
from functools import partial
from urllib.parse import urlencode

from geopy.adapters import AdapterHTTPError, get_retry_after
from geopy.exc import (
    GeocoderAuthenticationFailure,
    GeocoderQueryError,
    GeocoderQuotaExceeded,
    GeocoderRateLimited,
    GeocoderServiceError,
    GeocoderUnavailable,
)
from geopy.geocoders.base import DEFAULT_SENTINEL, Geocoder
from geopy.location import Location
from geopy.util import logger

__all__ = ("Mollusk", )


class Mollusk(Geocoder):
    """Geocoder using the Mollusk Geocoder API (United States addresses).

    Documentation at:
        https://geocoder.mollusk.io/docs

    API specification (OpenAPI):
        https://geocoder.mollusk.io/openapi.yaml

    Terms of Service:
        https://geocoder.mollusk.io/legal/terms

    Each answer carries an ``attribution`` list (in
    ``location.raw['attribution']``) which must be shown where the results
    are shown or resold.

    .. versionadded:: 2.6
    """

    structured_query_params = {
        'address',
        'street',
        'unit',
        'city',
        'county',
        'state',
        'zip',
        'candidate_id',
    }

    # Answer codes which come with a point. The other codes
    # (AMBIGUOUS, NO_MATCH, UNSUPPORTED, BAD_ADDRESS) have none.
    located_codes = {'OK', 'APPROXIMATE'}

    domain = 'geocoder.mollusk.io'
    geocode_path = '/v1/geocode'
    reverse_path = '/v1/reverse'

    def __init__(
            self,
            api_key,
            *,
            scheme=None,
            timeout=DEFAULT_SENTINEL,
            proxies=DEFAULT_SENTINEL,
            user_agent=None,
            ssl_context=DEFAULT_SENTINEL,
            adapter_factory=None,
            domain=None
    ):
        """
        :param str api_key: A Mollusk Geocoder API key
            (``mgk_live_...``, or ``mgk_test_...`` which answers from
            invented sample data only). It is sent in the ``Authorization``
            header, never in the URL.
            See https://geocoder.mollusk.io/docs

        :param str scheme:
            See :attr:`geopy.geocoders.options.default_scheme`.

        :param int timeout:
            See :attr:`geopy.geocoders.options.default_timeout`.

        :param dict proxies:
            See :attr:`geopy.geocoders.options.default_proxies`.

        :param str user_agent:
            See :attr:`geopy.geocoders.options.default_user_agent`.

        :type ssl_context: :class:`ssl.SSLContext`
        :param ssl_context:
            See :attr:`geopy.geocoders.options.default_ssl_context`.

        :param callable adapter_factory:
            See :attr:`geopy.geocoders.options.default_adapter_factory`.

        :param str domain: The API domain. Defaults to
            ``'geocoder.mollusk.io'``.
        """
        super().__init__(
            scheme=scheme,
            timeout=timeout,
            proxies=proxies,
            user_agent=user_agent,
            ssl_context=ssl_context,
            adapter_factory=adapter_factory,
        )
        self.api_key = api_key
        if domain:
            self.domain = domain.strip('/')

    def geocode(
            self,
            query,
            *,
            exactly_one=True,
            timeout=DEFAULT_SENTINEL
    ):
        """
        Return a location point by address.

        :param query: The address you wish to geocode.

            A string is sent as the whole address in one line.

            For a structured query, provide a dictionary whose keys
            are one of: `address`, `street`, `unit`, `city`, `county`,
            `state`, `zip` or `candidate_id`. Send either `address`
            or `street` (not both); `street` with `county` and `state`
            is enough. `zip` alone, or `city` with `state`, answers at
            the centre of that ZIP or city. Other keys are ignored.

            An ambiguous address returns ``None``. Its candidates are in
            the service's answer only, each with a `candidate_id` which
            can be sent as a structured query to get its point.
        :type query: dict or str

        :param bool exactly_one: Return one result or a list of results, if
            available. The service answers with at most one point, so the
            list has a single item.

        :param int timeout: Time, in seconds, to wait for the geocoding service
            to respond before raising a :class:`geopy.exc.GeocoderTimedOut`
            exception. Set this only if you wish to override, on this call
            only, the value set during the geocoder's initialization.

        :rtype: ``None``, :class:`geopy.location.Location` or a list of them, if
            ``exactly_one=False``.
        """
        if isinstance(query, collections.abc.Mapping):
            params = {
                key: val
                for key, val
                in query.items()
                if key in self.structured_query_params and val not in (None, '')
            }
        else:
            params = {'address': query}

        url = '?'.join((
            '%s://%s%s' % (self.scheme, self.domain, self.geocode_path),
            urlencode(params),
        ))
        logger.debug("%s.geocode: %s", self.__class__.__name__, url)
        callback = partial(self._parse_json, exactly_one=exactly_one)
        return self._call_geocoder(
            url, callback, timeout=timeout, headers=self._auth_headers()
        )

    def reverse(
            self,
            query,
            *,
            exactly_one=True,
            timeout=DEFAULT_SENTINEL,
            inside_parcel=False
    ):
        """
        Return an address by location point.

        :param query: The coordinates for which you wish to obtain the
            closest human-readable address.
        :type query: :class:`geopy.point.Point`, list or tuple of ``(latitude,
            longitude)``, or string as ``"%(latitude)s, %(longitude)s"``.

        :param bool exactly_one: Return one result or a list of results, if
            available. The service answers with at most one address, so the
            list has a single item.

        :param int timeout: Time, in seconds, to wait for the geocoding service
            to respond before raising a :class:`geopy.exc.GeocoderTimedOut`
            exception. Set this only if you wish to override, on this call
            only, the value set during the geocoder's initialization.

        :param bool inside_parcel: Look up the parcel at the point first and
            answer with an address of that parcel when it has one, instead
            of the nearest address.

        :rtype: ``None``, :class:`geopy.location.Location` or a list of them, if
            ``exactly_one=False``.
        """
        lat, lon = self._coerce_point_to_string(query).split(',')
        params = {'lat': lat, 'lon': lon}
        if inside_parcel:
            params['inside_parcel'] = 'true'

        url = '?'.join((
            '%s://%s%s' % (self.scheme, self.domain, self.reverse_path),
            urlencode(params),
        ))
        logger.debug("%s.reverse: %s", self.__class__.__name__, url)
        callback = partial(self._parse_json, exactly_one=exactly_one)
        return self._call_geocoder(
            url, callback, timeout=timeout, headers=self._auth_headers()
        )

    def _auth_headers(self):
        return {'Authorization': 'Bearer %s' % self.api_key}

    def _parse_json(self, page, exactly_one=True):
        """Return a Location from the service's answer, or None."""
        result = (page or {}).get('result') or {}
        if result.get('code') not in self.located_codes:
            return None
        lat = result.get('lat')
        lon = result.get('lon')
        if lat is None or lon is None:
            return None
        address = (result.get('address') or {}).get('formatted')
        location = Location(address, (lat, lon), page)
        if exactly_one:
            return location
        return [location]

    def _geocoder_exception_handler(self, error):
        """Map the service's errors (``{"error": {"code", "message",
        "request_id"}}``) to geopy exceptions."""
        if not isinstance(error, AdapterHTTPError):
            return
        status = error.status_code
        if status is None:
            return
        message = self._get_error_message(error)
        if status in (401, 403):
            raise GeocoderAuthenticationFailure(message) from error
        if status == 402:
            raise GeocoderQuotaExceeded(message) from error
        if status == 429:
            raise GeocoderRateLimited(
                message, retry_after=get_retry_after(error.headers)
            ) from error
        if status in (400, 413):
            raise GeocoderQueryError(message) from error
        if status == 503:
            raise GeocoderUnavailable(message) from error
        if status >= 500:
            raise GeocoderServiceError(message) from error

    def _get_error_message(self, error):
        """Build a message from the JSON error body, falling back to
        the raw text of the response."""
        try:
            body = json.loads(error.text or '')
            err = body['error']
            message = '%s: %s' % (err['code'], err.get('message', ''))
            if err.get('request_id'):
                message += ' (request_id %s)' % err['request_id']
            return message
        except (ValueError, KeyError, TypeError):
            return error.text or str(error)
