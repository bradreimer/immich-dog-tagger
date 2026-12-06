import json
from datetime import UTC, datetime

import httpx
import pytest

from immich_dog_tagger.immich import (
    ImmichAddAssetsToAlbumError,
    ImmichAssetNotFoundError,
    ImmichClient,
    ImmichDownloadError,
    ImmichGetAssetError,
    ImmichRemoveAssetsFromAlbumError,
    ImmichTagAssetsError,
    ImmichUntagAssetsError,
)


def test_default_timeout_is_more_generous_than_httpx_default():
    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    assert client.client.timeout == httpx.Timeout(60.0)


def test_timeout_is_configurable():
    client = ImmichClient(
        "http://immich.test",
        "secret",
        timeout=120.0,
    )

    assert client.client.timeout == httpx.Timeout(120.0)


def test_list_assets():
    def handler(request):
        assert request.headers["x-api-key"] == "secret"

        return httpx.Response(
            200,
            json={
                "assets": {
                    "items": [
                        {
                            "id": "abc123",
                            "originalFileName": "dog.jpg",
                            "checksum": "xyz",
                        }
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    client.client = httpx.Client(
        transport=transport,
        headers={
            "x-api-key": "secret",
        },
    )

    assets = client.list_assets()

    assert len(assets) == 1
    assert assets[0].id == "abc123"
    assert assets[0].filename == "dog.jpg"


def test_list_assets_follows_pagination():
    requests = []

    pages = {
        None: {
            "assets": {
                "items": [{"id": "1", "originalFileName": "a.jpg", "checksum": "a"}],
                "nextPage": "2",
            }
        },
        2: {
            "assets": {
                "items": [{"id": "2", "originalFileName": "b.jpg", "checksum": "b"}],
                "nextPage": None,
            }
        },
    }

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)

        return httpx.Response(200, json=pages[body.get("page")])

    transport = httpx.MockTransport(handler)

    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    client.client = httpx.Client(
        transport=transport,
        headers={"x-api-key": "secret"},
    )

    assets = client.list_assets()

    assert [asset.id for asset in assets] == ["1", "2"]
    assert requests[0].get("page") is None
    assert requests[1]["page"] == 2
    assert isinstance(requests[1]["page"], int)


def test_list_assets_requests_exif_and_people():
    """
    Immich only includes `exifInfo`/`people` in a /api/search/metadata
    response when the request opts in. Without these flags every asset comes
    back without location or recognized-people data, so the Asset cache
    behind the insights place/person facts (issue #94) stays empty and the
    parsing above never sees anything to parse.
    """

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))

        return httpx.Response(200, json={"assets": {"items": []}})

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.list_assets()

    assert bodies[0]["withExif"] is True
    assert bodies[0]["withPeople"] is True


def test_list_assets_parses_location_people_and_favorite():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "assets": {
                    "items": [
                        {
                            "id": "abc123",
                            "originalFileName": "dog.jpg",
                            "checksum": "xyz",
                            "isFavorite": True,
                            "exifInfo": {
                                "latitude": 47.6,
                                "longitude": -122.3,
                                "city": "Seattle",
                                "state": "Washington",
                                "country": "United States",
                            },
                            "people": [
                                {"id": "p1", "name": "Brad"},
                                {"id": "p2", "name": None},
                            ],
                        }
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    assets = client.list_assets()

    assert len(assets) == 1
    asset = assets[0]
    assert asset.is_favorite is True
    assert asset.latitude == 47.6
    assert asset.longitude == -122.3
    assert asset.city == "Seattle"
    assert asset.state == "Washington"
    assert asset.country == "United States"
    assert [person.id for person in asset.people] == ["p1", "p2"]
    assert asset.people[0].name == "Brad"
    assert asset.people[1].name is None


def test_list_assets_defaults_missing_metadata():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "assets": {
                    "items": [
                        {
                            "id": "abc123",
                            "originalFileName": "dog.jpg",
                            "checksum": "xyz",
                        }
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset = client.list_assets()[0]

    assert asset.is_favorite is False
    assert asset.latitude is None
    assert asset.city is None
    assert asset.people == ()
    assert asset.exif_width is None
    assert asset.exif_height is None
    assert asset.exif_orientation is None


def test_list_assets_parses_exif_dimensions_and_orientation():
    # Immich returns `orientation` as a string (the raw EXIF tag) and the
    # dimensions as numbers -- parsed defensively into ints either way, for
    # the stale-detection auto-repair check
    # (docs/specs/stale-detection-auto-repair.md).
    def handler(request):
        return httpx.Response(
            200,
            json={
                "assets": {
                    "items": [
                        {
                            "id": "abc123",
                            "originalFileName": "dog.jpg",
                            "checksum": "xyz",
                            "exifInfo": {
                                "exifImageWidth": 4032,
                                "exifImageHeight": 3024,
                                "orientation": "6",
                            },
                        }
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset = client.list_assets()[0]

    assert asset.exif_width == 4032
    assert asset.exif_height == 3024
    assert asset.exif_orientation == 6


def test_list_assets_tolerates_unparseable_orientation():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "assets": {
                    "items": [
                        {
                            "id": "abc123",
                            "originalFileName": "dog.jpg",
                            "checksum": "xyz",
                            "exifInfo": {"orientation": "unknown"},
                        }
                    ]
                }
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset = client.list_assets()[0]

    assert asset.exif_orientation is None


def test_download_asset():
    def handler(request):
        return httpx.Response(
            200,
            content=b"image-data",
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    client.client = httpx.Client(
        transport=transport,
    )

    data = client.download_asset("abc123")

    assert data == b"image-data"


def test_download_asset_requests_edited_rendition():
    """Issue #438: edits made in Immich (rotate, crop) apply to the download."""

    requests = []

    def handler(request):
        requests.append(request)

        return httpx.Response(200, content=b"edited-image")

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    data = client.download_asset("abc123")

    assert data == b"edited-image"
    assert len(requests) == 1
    assert requests[0].url.path == "/api/assets/abc123/original"
    assert requests[0].url.params["edited"] == "true"


def test_download_asset_falls_back_when_edited_is_rejected():
    """An Immich server without photo editing that rejects the parameter still works."""

    requests = []

    def handler(request):
        requests.append(request)

        if "edited" in request.url.params:
            return httpx.Response(
                400, json={"message": "property edited should not exist"}
            )

        return httpx.Response(200, content=b"original-image")

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    data = client.download_asset("abc123")

    assert data == b"original-image"
    assert len(requests) == 2
    assert "edited" not in requests[1].url.params


def test_download_asset_raises_when_fallback_also_fails():
    def handler(request):
        return httpx.Response(400, json={"message": "bad request"})

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(ImmichDownloadError):
        client.download_asset("abc123")


def test_remove_assets_from_album():
    captured = {}

    def handler(request):
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["body"] = request.content

        return httpx.Response(200, json=[{"id": "asset1", "success": True}])

    transport = httpx.MockTransport(handler)

    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    client.client = httpx.Client(
        transport=transport,
        headers={"x-api-key": "secret"},
    )

    client.remove_assets_from_album("album1", ["asset1", "asset2"])

    assert captured["method"] == "DELETE"
    assert captured["url"] == "http://immich.test/api/albums/album1/assets"
    assert json.loads(captured["body"]) == {"ids": ["asset1", "asset2"]}


def test_add_assets_to_album_batches_large_asset_lists():
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=[{"id": "assetX", "success": True}])

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset_ids = [f"asset{i}" for i in range(250)]

    client.add_assets_to_album("album1", asset_ids)

    assert len(requests) == 2
    assert [len(req["ids"]) for req in requests] == [200, 50]


def test_add_assets_to_album_raises_on_partial_failure():
    """Issue #259: Immich's bulk membership endpoints return HTTP 200 with a per-asset
    success/error array even when every asset was rejected (e.g. no_permission) -- that must not
    be silently treated as a success."""

    def handler(request):
        return httpx.Response(
            200,
            json=[
                {"id": "asset1", "success": True},
                {"id": "asset2", "success": False, "error": "no_permission"},
            ],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichAddAssetsToAlbumError):
        client.add_assets_to_album("album1", ["asset1", "asset2"])


def test_add_assets_to_album_ignores_duplicate_results():
    """A `duplicate` result just means the asset was already in the album -- not a failure."""

    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "duplicate"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.add_assets_to_album("album1", ["asset1"])


def test_remove_assets_from_album_raises_on_partial_failure():
    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "no_permission"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichRemoveAssetsFromAlbumError):
        client.remove_assets_from_album("album1", ["asset1"])


def test_remove_assets_from_album_ignores_not_found_results():
    """Issue #278: a `not_found` result on a remove means the asset was already not a member
    (e.g. removed by a previous sync attempt) -- not a failure."""

    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "not_found"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.remove_assets_from_album("album1", ["asset1"])


def test_remove_assets_from_album_raises_on_error():
    def handler(request):
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(handler)

    client = ImmichClient(
        "http://immich.test",
        "secret",
    )

    client.client = httpx.Client(transport=transport)

    with pytest.raises(ImmichRemoveAssetsFromAlbumError):
        client.remove_assets_from_album("album1", ["asset1"])


def test_list_tags():
    def handler(request):
        assert request.headers["x-api-key"] == "secret"

        return httpx.Response(
            200,
            json=[{"id": "tag1", "name": "Dog - Fibs"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    tags = client.list_tags()

    assert tags == [{"id": "tag1", "name": "Dog - Fibs"}]


def test_create_tag():
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)

        return httpx.Response(201, json={"id": "tag1", "name": "Dog - Fibs"})

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    tag_id = client.create_tag("Dog - Fibs")

    assert tag_id == "tag1"
    assert captured["body"] == {"name": "Dog - Fibs"}


def test_tag_assets():
    captured = {}

    def handler(request):
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)

        return httpx.Response(200, json=[{"success": True}])

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.tag_assets("tag1", ["asset1", "asset2"])

    assert captured["method"] == "PUT"
    assert captured["url"] == "http://immich.test/api/tags/tag1/assets"
    assert captured["body"] == {"ids": ["asset1", "asset2"]}


def test_tag_assets_batches_large_asset_lists():
    """Issue #243: a single identity with a large number of assets must not
    require one giant request to fit inside the Immich timeout -- it's split
    into fixed-size batches instead."""
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=[{"success": True}])

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset_ids = [f"asset{i}" for i in range(450)]

    client.tag_assets("tag1", asset_ids)

    assert len(requests) == 3
    assert [len(req["ids"]) for req in requests] == [200, 200, 50]
    assert [id for req in requests for id in req["ids"]] == asset_ids


def test_tag_assets_sends_no_request_for_empty_asset_list():
    def handler(request):
        raise AssertionError("no request should be made for an empty asset list")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport)

    client.tag_assets("tag1", [])


def test_tag_assets_raises_on_error():
    def handler(request):
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport)

    with pytest.raises(ImmichTagAssetsError):
        client.tag_assets("tag1", ["asset1"])


def test_tag_assets_raises_on_partial_failure():
    """Issue #259: tagging uses the stricter TagAsset permission (tags aren't shareable in
    Immich), so an asset an album-add would happily accept can still come back rejected here --
    HTTP 200, but with success: false in the per-asset body. That must raise, not be swallowed,
    so the identity is retried on the next sync instead of being recorded as tagged."""

    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "no_permission"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichTagAssetsError):
        client.tag_assets("tag1", ["asset1"])


def test_tag_assets_ignores_duplicate_results():
    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "duplicate"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.tag_assets("tag1", ["asset1"])


def test_untag_assets():
    captured = {}

    def handler(request):
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)

        return httpx.Response(200, json=[{"success": True}])

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.untag_assets("tag1", ["asset1", "asset2"])

    assert captured["method"] == "DELETE"
    assert captured["url"] == "http://immich.test/api/tags/tag1/assets"
    assert captured["body"] == {"ids": ["asset1", "asset2"]}


def test_untag_assets_raises_on_error():
    def handler(request):
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport)

    with pytest.raises(ImmichUntagAssetsError):
        client.untag_assets("tag1", ["asset1"])


def test_untag_assets_raises_on_partial_failure():
    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "no_permission"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichUntagAssetsError):
        client.untag_assets("tag1", ["asset1"])


def test_untag_assets_ignores_not_found_results():
    """Issue #278: a `not_found` result on an untag means the asset was already not tagged --
    not a failure. (`duplicate`, the add-side benign code, doesn't apply here and still raises.)"""

    def handler(request):
        return httpx.Response(
            200,
            json=[{"id": "asset1", "success": False, "error": "not_found"}],
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    client.untag_assets("tag1", ["asset1"])


def test_client_creation():
    from immich_dog_tagger.immich import ImmichClient

    client = ImmichClient(
        "https://immich.example.com",
        "secret",
    )

    assert client.client is not None


def test_get_asset_fetches_single_asset_by_id():
    # Issue #326: AssetRepairService refreshes one asset's metadata without
    # paging the whole library through list_assets().
    requests = []

    def handler(request):
        requests.append(request)

        return httpx.Response(
            200,
            json={
                "id": "abc123",
                "originalFileName": "dog.jpg",
                "checksum": "xyz",
                "fileCreatedAt": "2024-05-01T12:00:00.000Z",
                "isFavorite": True,
                "exifInfo": {
                    "latitude": 47.6,
                    "longitude": -122.3,
                    "city": "Seattle",
                    "state": "Washington",
                    "country": "United States",
                    "exifImageWidth": 4000,
                    "exifImageHeight": 3000,
                    "orientation": "1",
                },
                "people": [{"id": "p1", "name": "Brad"}],
            },
        )

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    asset = client.get_asset("abc123")

    assert len(requests) == 1
    assert requests[0].url.path == "/api/assets/abc123"
    assert asset.id == "abc123"
    assert asset.filename == "dog.jpg"
    assert asset.is_favorite is True
    assert asset.latitude == 47.6
    assert asset.city == "Seattle"
    assert asset.exif_width == 4000
    assert [person.id for person in asset.people] == ["p1"]


def test_get_asset_raises_on_http_error():
    def handler(request):
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichGetAssetError):
        client.get_asset("does-not-exist")


@pytest.mark.parametrize("status_code", [400, 404])
def test_get_asset_raises_not_found_when_immich_has_no_such_asset(status_code):
    # Issue #370: Immich answers 400 "Not found or no asset.read access" (or
    # 404) for a deleted asset's ID.
    def handler(request):
        return httpx.Response(status_code, text="Not found or no asset.read access")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichAssetNotFoundError):
        client.get_asset("deleted")


@pytest.mark.parametrize("status_code", [401, 403, 500, 503])
def test_get_asset_other_errors_are_not_not_found(status_code):
    # A credential, permission or server failure says nothing about whether
    # the photo still exists, so it must never read as "not found".
    def handler(request):
        return httpx.Response(status_code, text="nope")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichGetAssetError) as excinfo:
        client.get_asset("abc123")

    assert not isinstance(excinfo.value, ImmichAssetNotFoundError)


def test_get_asset_raises_on_connection_error():
    # Issue #350: a malformed/unreachable configured URL (or any other httpx failure short of
    # a response, e.g. DNS/connection/TLS errors) must surface as ImmichGetAssetError too, not
    # propagate raw -- that's what lets AssetRepairService turn it into a friendly failure
    # message instead of an unhandled 500.
    def handler(request):
        raise httpx.ConnectError("connection refused")

    transport = httpx.MockTransport(handler)

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=transport, headers={"x-api-key": "secret"})

    with pytest.raises(ImmichGetAssetError):
        client.get_asset("abc123")


def test_tag_assets_attempts_every_batch_even_when_one_is_rejected():
    """Issue #407: a rejected batch used to abort the batches after it, leaving the rest of a
    large identity untagged. Every batch is now attempted and the failure raised afterwards."""
    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body["ids"])
        if len(requests) == 1:
            return httpx.Response(
                200,
                json=[
                    {"id": i, "success": False, "error": "no_permission"}
                    for i in body["ids"]
                ],
            )
        return httpx.Response(200, json=[{"id": "x", "success": True}])

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(ImmichTagAssetsError) as excinfo:
        client.tag_assets("tag1", [f"asset{i}" for i in range(250)])

    assert [len(ids) for ids in requests] == [200, 50]
    assert excinfo.value.permission_denied is True
    assert len(excinfo.value.failures) == 200


def test_add_assets_to_album_continues_past_an_http_error_batch():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json=[])

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(ImmichAddAssetsToAlbumError, match="boom"):
        client.add_assets_to_album("album1", [f"asset{i}" for i in range(250)])

    assert len(calls) == 2


def test_get_album_asset_ids():
    def handler(request):
        assert request.url.path == "/api/albums/album1"
        return httpx.Response(
            200, json={"id": "album1", "assets": [{"id": "a"}, {"id": "b"}]}
        )

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    assert client.get_album_asset_ids("album1") == {"a", "b"}


def test_get_tag_asset_ids_pages_through_search_results():
    pages = []

    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/api/search/metadata"
        assert body["tagIds"] == ["tag1"]
        pages.append(body["page"])
        if body["page"] == 1:
            return httpx.Response(
                200, json={"assets": {"items": [{"id": "a"}], "nextPage": "2"}}
            )
        return httpx.Response(
            200, json={"assets": {"items": [{"id": "b"}], "nextPage": None}}
        )

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    assert client.get_tag_asset_ids("tag1") == {"a", "b"}
    assert pages == [1, 2]


def test_list_assets_sends_updated_after_only_when_given():
    """Issue #440: an incremental scan filters on Immich's updatedAt."""
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"assets": {"items": [], "nextPage": None}})

    client = ImmichClient("http://immich.test", "secret")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))

    client.list_assets()
    client.list_assets(updated_after=datetime(2026, 12, 1, 8, 30, tzinfo=UTC))

    assert "updatedAfter" not in requests[0]
    assert requests[1]["updatedAfter"] == "2026-12-01T08:30:00Z"
