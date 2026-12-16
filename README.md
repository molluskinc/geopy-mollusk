# geopy-mollusk (private staging)

A Mollusk Geocoder provider for [geopy](https://github.com/geopy/geopy), staged here
before anything is sent upstream. Nothing in this repo has been submitted to geopy.
The owner reviews it first.

## Branches

| Branch | What it holds |
| --- | --- |
| `main` | This README only. |
| `upstream-master` | geopy's `master` as cloned (2.5.0, `402cbba`), with no changes. |
| `mollusk-provider` | One commit on top of `upstream-master`: the provider, tests, docs entry, CI secret name. This is the branch an upstream PR would come from. |

Files changed on `mollusk-provider`:

- `geopy/geocoders/mollusk.py`: `class Mollusk(Geocoder)` with `geocode` and `reverse`
- `geopy/geocoders/__init__.py`: `__all__`, the import, `SERVICE_TO_GEOCODER["mollusk"]`
- `docs/index.rst`: the autoclass entry, in alphabetical order after MapTiler
- `test/geocoders/mollusk.py`: offline unit tests (a fake adapter, invented `ZZ` sample data) and live tests that skip without `MOLLUSK_KEY`
- `.github/workflows/ci.yml`: `MOLLUSK_KEY` in the secrets list, as geopy's CONTRIBUTING asks

## Running the tests

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev-test,dev-lint,requests,aiohttp]'
make lint
python -m pytest --skip-tests-requiring-internet test/geocoders/mollusk.py   # offline
MOLLUSK_KEY=mgk_live_... python -m pytest test/geocoders/mollusk.py          # live
```

## Submitting upstream (after the owner's review)

1. Fork geopy/geopy from a Mollusk account.
2. Push `mollusk-provider` to the fork. Rebase it on geopy's current `master` first.
3. Run the live tests with a real key. geopy's PR builds run offline only, so the PR should say the live tests passed locally.
4. Open the PR with the text below. Set `versionadded` in the class docstring to whatever release the maintainer names.
5. Offer the maintainer a key for the `MOLLUSK_KEY` CI secret only if they ask. Keys never go in the PR.

### Draft PR text (ready to paste)

Title: `Add Mollusk geocoder`

```markdown
This adds `geopy.geocoders.Mollusk`, a geocoder for the Mollusk Geocoder API
(https://geocoder.mollusk.io/docs), which geocodes and reverse-geocodes
United States addresses.

**What's included**

- `geopy/geocoders/mollusk.py`: `Mollusk(Geocoder)` with `geocode` and `reverse`.
  - `geocode` takes a one-line address, or a dict with any of `address`, `street`,
    `unit`, `city`, `county`, `state`, `zip` and `candidate_id`.
  - `reverse` takes a point and an optional `inside_parcel=True`, which answers with
    an address of the parcel at the point when it has one.
  - The service answers with at most one point, so `exactly_one=False` returns a
    one-item list. An ambiguous address, no match or unreadable input returns `None`.
  - `Location.raw` is the whole JSON answer. The match is under `raw["result"]`, and
    `raw["attribution"]` holds the credit lines the terms ask users to show.
  - The API key goes in the `Authorization: Bearer` header, never in the URL.
  - Errors: 401/403 raise `GeocoderAuthenticationFailure`, 402 raises
    `GeocoderQuotaExceeded`, 429 raises `GeocoderRateLimited` (with `retry_after`
    from `Retry-After`), 400/413 raise `GeocoderQueryError`, 503 raises
    `GeocoderUnavailable`, and other 5xx raise `GeocoderServiceError`. The
    service's error code and request id are in the exception message.
- Registered in `geopy/geocoders/__init__.py` (`__all__`, imports,
  `SERVICE_TO_GEOCODER["mollusk"]`) and in `docs/index.rst`.
- `test/geocoders/mollusk.py`:
  - live tests through `BaseTestGeocoder`, which skip without `MOLLUSK_KEY`.
    `MOLLUSK_KEY` is added to `.github/workflows/ci.yml`.
  - offline unit tests (`TestUnitMollusk`) with a fake adapter. They check the
    request URL, the parameters, the auth header and the error mapping. The
    canned answers are the service's own invented sample data (a fictional state
    "ZZ"), not captured real results.

**Testing**

- `make lint` passes.
- `pytest --skip-tests-requiring-internet` passes (the whole suite, and
  `test/geocoders/mollusk.py` with both the requests and aiohttp adapters).
- The live tests pass locally with a real key
  (`MOLLUSK_KEY=... pytest test/geocoders/mollusk.py`). <!-- confirm before pasting: step 3 -->
- `make -C docs dummy` builds with no new warnings.

I'm happy to provide a key for the CI secret if that's useful.

Disclosure: I work on the Mollusk Geocoder.
```

## Fallback: a standalone `geopy-mollusk` package

If upstream declines, or takes a long time, publish the same class as its own package.
The name `geopy-mollusk` was free on PyPI on 2026-12-16.

- **Layout**: `src/geopy_mollusk/__init__.py` exporting `Mollusk` (the same module, importing
  from `geopy.geocoders.base`, `geopy.adapters`, `geopy.exc`), plus `pyproject.toml`, `LICENSE`
  (MIT, like geopy) and a README.
- **Dependency**: `geopy>=2.2,<3`. 2.2 is the first release with `GeocoderRateLimited.retry_after`
  and `get_retry_after`.
- **Use**: `from geopy_mollusk import Mollusk`. geopy has no plugin registry, so
  `get_geocoder_for_service("mollusk")` will not find it. The README says so. The class works
  with `RateLimiter`, async adapters and everything else that takes a geopy geocoder.
- **Tests**: copy `TestUnitMollusk` with its fake adapter (no network), plus a live smoke test
  gated by `MOLLUSK_KEY`. Run CI on the supported Python versions against the lowest and newest
  geopy.
- **Repo and release**: a public `molluskinc/geopy-mollusk` (or a folder in `molluskinc/mollusk`),
  released to PyPI by trusted publishing from a tag, as `mollusk-python` is. Version 0.1.0.
- **Keep in step**: if upstream accepts the provider later, release a last version whose
  `Mollusk` is `geopy.geocoders.Mollusk`, with a deprecation note.

Each of these steps goes public, so each needs the owner's yes.
