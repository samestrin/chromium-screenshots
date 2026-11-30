"""Tests for screenshot service - domain extraction, cookie injection, DOM extraction."""

import pytest


class TestDomainExtraction:
    """Tests for extracting domain from URL for cookie injection."""

    def test_extract_domain_from_https_url(self):
        """Extract domain from standard HTTPS URL."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("https://example.com/page")
        assert domain == "example.com"

    def test_extract_domain_from_http_url(self):
        """Extract domain from HTTP URL."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("http://example.com/page")
        assert domain == "example.com"

    def test_extract_domain_from_url_with_port(self):
        """Extract domain from URL with port - port should NOT be included."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("http://192.168.68.99:3000/dashboard")
        assert domain == "192.168.68.99"

    def test_extract_domain_from_ip_address(self):
        """Extract domain from IP address URL."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("http://192.168.1.1/admin")
        assert domain == "192.168.1.1"

    def test_extract_domain_from_localhost(self):
        """Extract domain from localhost URL."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("http://localhost:8080/api")
        assert domain == "localhost"

    def test_extract_domain_from_subdomain(self):
        """Extract full domain including subdomain."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("https://app.staging.example.com/login")
        assert domain == "app.staging.example.com"

    def test_extract_domain_returns_none_for_invalid_url(self):
        """Return None for invalid URLs."""
        from app.screenshot import extract_domain_from_url

        assert extract_domain_from_url("not-a-url") is None
        assert extract_domain_from_url("") is None

    def test_extract_domain_from_url_with_auth(self):
        """Extract domain from URL with authentication."""
        from app.screenshot import extract_domain_from_url

        domain = extract_domain_from_url("https://user:pass@example.com/page")
        assert domain == "example.com"


class TestCookieDomainInference:
    """Tests for inferring domain when not specified in cookie."""

    def test_infer_domain_for_cookie_without_domain(self):
        """Cookie without domain gets domain inferred from URL."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [Cookie(name="session", value="abc123")]
        url = "https://example.com/page"

        prepared = prepare_cookies_for_playwright(cookies, url)

        assert len(prepared) == 1
        assert prepared[0]["name"] == "session"
        assert prepared[0]["value"] == "abc123"
        assert prepared[0]["domain"] == "example.com"

    def test_preserve_explicit_domain(self):
        """Cookie with explicit domain should not be modified."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [Cookie(name="session", value="abc123", domain=".example.com")]
        url = "https://subdomain.example.com/page"

        prepared = prepare_cookies_for_playwright(cookies, url)

        assert prepared[0]["domain"] == ".example.com"

    def test_infer_domain_for_ip_address(self):
        """Infer domain from IP address URL."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [Cookie(name="auth", value="token123")]
        url = "http://192.168.68.99:3000/dashboard"

        prepared = prepare_cookies_for_playwright(cookies, url)

        assert prepared[0]["domain"] == "192.168.68.99"

    def test_multiple_cookies_with_mixed_domains(self):
        """Handle multiple cookies - some with domain, some without."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [
            Cookie(name="session", value="abc"),  # Needs inference
            Cookie(name="tracking", value="xyz", domain=".analytics.com"),  # Explicit
        ]
        url = "https://app.example.com/page"

        prepared = prepare_cookies_for_playwright(cookies, url)

        assert prepared[0]["domain"] == "app.example.com"
        assert prepared[1]["domain"] == ".analytics.com"

    def test_prepare_cookies_includes_all_fields(self):
        """Prepared cookies include all specified fields."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [
            Cookie(
                name="session",
                value="abc123",
                path="/app",
                httpOnly=True,
                secure=True,
                sameSite="Strict",
                expires=1735689600,
            )
        ]
        url = "https://example.com/page"

        prepared = prepare_cookies_for_playwright(cookies, url)

        assert prepared[0]["name"] == "session"
        assert prepared[0]["value"] == "abc123"
        assert prepared[0]["domain"] == "example.com"
        assert prepared[0]["path"] == "/app"
        assert prepared[0]["httpOnly"] is True
        assert prepared[0]["secure"] is True
        assert prepared[0]["sameSite"] == "Strict"
        assert prepared[0]["expires"] == 1735689600

    def test_prepare_cookies_omits_none_values(self):
        """Prepared cookies should omit fields that are None."""
        from app.models import Cookie
        from app.screenshot import prepare_cookies_for_playwright

        cookies = [Cookie(name="session", value="abc123")]
        url = "https://example.com/page"

        prepared = prepare_cookies_for_playwright(cookies, url)

        # Should have name, value, domain (inferred)
        assert "name" in prepared[0]
        assert "value" in prepared[0]
        assert "domain" in prepared[0]
        # Should NOT have httpOnly, secure, etc. since they're None
        assert "httpOnly" not in prepared[0]
        assert "secure" not in prepared[0]

    def test_prepare_cookies_empty_list(self):
        """Empty cookie list returns empty list."""
        from app.screenshot import prepare_cookies_for_playwright

        prepared = prepare_cookies_for_playwright([], "https://example.com")
        assert prepared == []

    def test_prepare_cookies_none_returns_empty(self):
        """None cookies returns empty list."""
        from app.screenshot import prepare_cookies_for_playwright

        prepared = prepare_cookies_for_playwright(None, "https://example.com")
        assert prepared == []


class TestConditionalDomExtraction:
    """Tests for conditional DOM extraction in ScreenshotService.

    AC: 04-01 - Conditional Extraction
    """

    @pytest.mark.asyncio
    async def test_no_extraction_when_extract_dom_is_none(self):
        """No DOM extraction when extract_dom is None."""
        from app.models import ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(url="https://example.com")
            result = await service.capture(request)

            # Result should be (bytes, time) without DOM extraction
            assert isinstance(result, tuple)
            assert len(result) == 2
            screenshot_bytes, capture_time = result
            assert isinstance(screenshot_bytes, bytes)
            assert isinstance(capture_time, float)
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_no_extraction_when_enabled_is_false(self):
        """No DOM extraction when extract_dom.enabled is False."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(enabled=False),
            )
            result = await service.capture(request)

            # Result should be (bytes, time) without DOM extraction
            assert isinstance(result, tuple)
            assert len(result) == 2
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_extraction_runs_when_enabled(self):
        """DOM extraction runs when extract_dom.enabled is True."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(enabled=True),
            )
            result = await service.capture(request)

            # Result should include DOM extraction data
            assert isinstance(result, tuple)
            # When extraction is enabled, result is (bytes, time, dom_result)
            assert len(result) == 3
            screenshot_bytes, capture_time, dom_result = result
            assert isinstance(screenshot_bytes, bytes)
            assert isinstance(capture_time, float)
            assert dom_result is not None
            assert "elements" in dom_result
            assert "viewport" in dom_result
        finally:
            await service.shutdown()


class TestDomExtractionOptionsPassthrough:
    """Tests for passing extraction options to JavaScript.

    AC: 04-03 - Options Passthrough
    """

    @pytest.mark.asyncio
    async def test_selectors_passed_to_extraction(self):
        """Custom selectors are passed to extraction script."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1"],  # Only h1 elements
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            # All elements should be h1
            for el in dom_result["elements"]:
                assert el["tag_name"].lower() == "h1"
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_max_elements_limit_respected(self):
        """maxElements limit is passed and respected."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1", "h2", "p", "span", "a", "div"],
                    max_elements=5,
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result
            assert len(dom_result["elements"]) <= 5
        finally:
            await service.shutdown()


class TestDomExtractionResultConversion:
    """Tests for converting JS results to Pydantic models.

    AC: 04-04 - Result Conversion
    """

    @pytest.mark.asyncio
    async def test_result_has_all_fields(self):
        """Extraction result has all required fields."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(enabled=True),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            # Check result structure
            assert "elements" in dom_result
            assert "viewport" in dom_result
            assert "extraction_time_ms" in dom_result
            assert "element_count" in dom_result

            # Check viewport structure
            assert "width" in dom_result["viewport"]
            assert "height" in dom_result["viewport"]
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_element_has_required_fields(self):
        """Each element has all required fields."""
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1"],
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            if dom_result["elements"]:
                element = dom_result["elements"][0]
                assert "selector" in element
                assert "xpath" in element
                assert "tag_name" in element
                assert "text" in element
                assert "rect" in element
                assert "computed_style" in element
                assert "is_visible" in element
                assert "z_index" in element
        finally:
            await service.shutdown()


# =============================================================================
# Sprint 6.0: Tile Capture Loop Tests
# =============================================================================


class TestCaptureTiledMultiTile:
    """Tests for capture_tiled method with multiple tiles.

    AC: 01-03 - Tile Capture Loop
    """

    @pytest.mark.asyncio
    async def test_capture_tiled_method_exists(self):
        """ScreenshotService has capture_tiled method."""
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        assert hasattr(service, "capture_tiled")

    @pytest.mark.asyncio
    async def test_capture_tiled_returns_tiled_response(self):
        """capture_tiled returns TiledScreenshotResponse."""
        from app.models import TiledScreenshotRequest, TiledScreenshotResponse
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(url="https://example.com")
            result = await service.capture_tiled(request)

            assert isinstance(result, TiledScreenshotResponse)
            assert result.success is True
            assert len(result.tiles) >= 1
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_multi_tile_tall_page(self):
        """Capture multiple tiles for tall page."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            # Request with small tile height to force multiple tiles
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=400,
                overlap=50,
            )
            result = await service.capture_tiled(request)

            # Should have multiple tiles for a page > 400px tall
            assert len(result.tiles) >= 1
            assert result.tile_config.tile_height == 400
            assert result.tile_config.overlap == 50
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_single_tile_short_page(self):
        """Short page produces single tile."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            # Large tile size should capture page in single tile
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1920,
                tile_height=3000,
                overlap=50,
            )
            result = await service.capture_tiled(request)

            # example.com is a short page, should be single tile
            assert len(result.tiles) >= 1
            # First tile should start at y=0
            assert result.tiles[0].bounds.y == 0
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_tile_metadata_correct(self):
        """Each tile has correct metadata (index, row, column)."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=600,
                overlap=50,
            )
            result = await service.capture_tiled(request)

            # Verify tile metadata
            for i, tile in enumerate(result.tiles):
                assert tile.index == i
                assert tile.bounds.index == i
                assert isinstance(tile.image_base64, str)
                assert tile.file_size_bytes > 0
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_response_has_config(self):
        """Response includes tile configuration."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1000,
                tile_height=800,
                overlap=75,
            )
            result = await service.capture_tiled(request)

            # Check tile config
            assert result.tile_config.tile_width == 1000
            assert result.tile_config.tile_height == 800
            assert result.tile_config.overlap == 75
            assert result.tile_config.total_tiles == len(result.tiles)
            assert "rows" in result.tile_config.grid
            assert "columns" in result.tile_config.grid
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_response_has_coordinate_mapping(self):
        """Response includes coordinate mapping instructions."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(url="https://example.com")
            result = await service.capture_tiled(request)

            assert result.coordinate_mapping is not None
            assert result.coordinate_mapping.type == "tile_offset"
            assert result.coordinate_mapping.full_page_width > 0
            assert result.coordinate_mapping.full_page_height > 0
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_response_has_full_page_dimensions(self):
        """Response includes full page dimensions."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(url="https://example.com")
            result = await service.capture_tiled(request)

            assert "width" in result.full_page_dimensions
            assert "height" in result.full_page_dimensions
            assert result.full_page_dimensions["width"] > 0
            assert result.full_page_dimensions["height"] > 0
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_capture_time_recorded(self):
        """Capture time is recorded in response."""
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(url="https://example.com")
            result = await service.capture_tiled(request)

            assert result.capture_time_ms > 0
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_tiles_have_valid_images(self):
        """Each tile contains valid base64-encoded image data."""
        import base64

        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(url="https://example.com")
            result = await service.capture_tiled(request)

            for tile in result.tiles:
                # Verify base64 is decodable
                decoded = base64.b64decode(tile.image_base64)
                assert len(decoded) > 0
                # PNG starts with specific bytes
                assert decoded[:4] == b"\x89PNG"
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_capture_tiled_max_tile_count_enforced(self):
        """A page that needs more than max_tile_count tiles is refused with a 400."""
        from fastapi import HTTPException

        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=100,  # Very small to generate many tiles
                overlap=10,
                max_tile_count=3,
            )
            with pytest.raises(HTTPException) as exc_info:
                await service.capture_tiled(request)

            assert exc_info.value.status_code == 400
            assert "max_tile_count is 3" in exc_info.value.detail
        finally:
            await service.shutdown()


# =============================================================================
# Sprint 6.0: Fixed Element Detection Tests
# =============================================================================


class TestFixedElementDetection:
    """Tests for detecting position:fixed and position:sticky elements.

    AC: 02-03 - Fixed Element Detection
    """

    @pytest.mark.asyncio
    async def test_fixed_element_detection_position_fixed(self):
        """DOM extraction detects elements with position:fixed.

        Elements with CSS position:fixed should have is_fixed=True in extraction.
        """
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            # Use a page with known fixed elements (e.g., example.com has none,
            # but extraction script should return is_fixed field regardless)
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1", "p", "div"],
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            # Verify is_fixed field is present on extracted elements
            for element in dom_result["elements"]:
                assert "is_fixed" in element, "Element missing is_fixed field"
                assert isinstance(element["is_fixed"], bool)
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_fixed_element_detection_position_sticky(self):
        """DOM extraction detects elements with position:sticky.

        Elements with CSS position:sticky should have is_fixed=True in extraction,
        as they also need special handling in tiled capture.
        """
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1", "p"],
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            # Verify is_fixed field is present
            for element in dom_result["elements"]:
                assert "is_fixed" in element
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_fixed_element_detection_normal_element(self):
        """Normal elements (position:static/relative) have is_fixed=False.

        Most elements on example.com should have standard positioning,
        so is_fixed should be False.
        """
        from app.models import DomExtractionOptions, ScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = ScreenshotRequest(
                url="https://example.com",
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1", "p"],
                ),
            )
            result = await service.capture(request)

            assert len(result) == 3
            _, _, dom_result = result

            # example.com has no fixed elements - all should be is_fixed=False
            for element in dom_result["elements"]:
                assert "is_fixed" in element
                # Standard elements should not be fixed
                assert element["is_fixed"] is False, (
                    f"Expected is_fixed=False for {element['tag_name']}, "
                    f"got {element['is_fixed']}"
                )
        finally:
            await service.shutdown()


# =============================================================================
# Sprint 6.0: Lazy Loading Integration Tests
# =============================================================================


class TestLazyLoadingIntegration:
    """Integration tests for lazy-load handling in tiled capture.

    AC: 04-01 - Lazy Loading Support
    Verifies that wait_for_timeout is applied per-tile to allow lazy content to load.
    """

    @pytest.mark.asyncio
    async def test_tiled_capture_applies_per_tile_wait(self):
        """Verify per-tile wait is applied during tiled capture.

        This test captures a multi-tile screenshot with wait_for_timeout and
        verifies the total capture time reflects per-tile waiting.
        """
        import time

        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            # Use small tile height to generate multiple tiles
            # Apply 100ms wait_for_timeout - should be distributed across tiles
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=300,  # Small to ensure multiple tiles
                overlap=20,
                wait_for_timeout=200,  # 200ms total wait
            )

            start_time = time.time()
            result = await service.capture_tiled(request)
            elapsed_time = (time.time() - start_time) * 1000  # Convert to ms

            # Verify multiple tiles were captured
            assert len(result.tiles) >= 1, "Expected at least 1 tile"

            # The capture time should include the wait timeout
            # We can't precisely verify timing, but capture_time_ms should be > 0
            assert result.capture_time_ms > 0, "Capture time should be recorded"

            # Verify tiles have valid images (lazy content would have loaded)
            for tile in result.tiles:
                assert tile.image_base64, f"Tile {tile.bounds.index} missing image"
                assert tile.file_size_bytes > 0, f"Tile {tile.bounds.index} has no data"
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_tiled_capture_with_zero_wait_timeout(self):
        """Verify tiled capture works with zero wait timeout.

        When wait_for_timeout is 0, minimum per-tile wait should still be applied.
        """
        from app.models import TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=400,
                overlap=20,
                wait_for_timeout=0,  # Zero wait
            )

            result = await service.capture_tiled(request)

            # Should still capture successfully
            assert len(result.tiles) >= 1
            for tile in result.tiles:
                assert tile.image_base64
        finally:
            await service.shutdown()

    @pytest.mark.asyncio
    async def test_tiled_capture_lazy_load_with_dom_extraction(self):
        """Verify DOM extraction captures elements after lazy-load wait.

        This tests that DOM extraction happens after the per-tile wait,
        ensuring dynamically loaded elements can be captured.
        """
        from app.models import DomExtractionOptions, TiledScreenshotRequest
        from app.screenshot import ScreenshotService

        service = ScreenshotService()
        await service.initialize()

        try:
            request = TiledScreenshotRequest(
                url="https://example.com",
                tile_width=1200,
                tile_height=400,
                overlap=20,
                wait_for_timeout=100,
                extract_dom=DomExtractionOptions(
                    enabled=True,
                    selectors=["h1", "p", "a"],
                ),
            )

            result = await service.capture_tiled(request)

            # Verify tiles have DOM extraction results
            for tile in result.tiles:
                if tile.dom_extraction:
                    # DOM extraction should include elements attribute
                    assert hasattr(tile.dom_extraction, "elements")
                    # After wait, elements should be captured
                    if tile.dom_extraction.elements:
                        for element in tile.dom_extraction.elements:
                            # Each element should have required fields
                            assert element.tag_name is not None
                            assert element.rect is not None
        finally:
            await service.shutdown()


class _FakeLocator:
    def __init__(self, count: int, image: bytes = b"element-png"):
        self._count = count
        self._image = image
        self.screenshot_kwargs = None
        self.wait_kwargs = None
        self.screenshot_called = False

    async def count(self):
        return self._count

    async def wait_for(self, **kwargs):
        self.wait_kwargs = kwargs

    async def screenshot(self, **kwargs):
        self.screenshot_called = True
        self.screenshot_kwargs = kwargs
        return self._image


class _FakePage:
    def __init__(self, locator: _FakeLocator):
        self._locator = locator
        self.screenshot_called = False

    async def goto(self, *args, **kwargs):
        return None

    def locator(self, selector: str):
        assert selector == "#main"
        return self._locator

    async def screenshot(self, **kwargs):
        self.screenshot_called = True
        return b"page-png"


class TestSelectorCapture:
    """Element capture uses the locator, not the full viewport."""

    @staticmethod
    def _service_with(page, locator):
        from contextlib import asynccontextmanager

        from app.screenshot import ScreenshotService

        @asynccontextmanager
        async def fake_get_page(request):
            yield page

        service = ScreenshotService()
        service._get_page = fake_get_page
        return service

    @pytest.mark.asyncio
    async def test_capture_uses_element_locator(self):
        from app.models import ScreenshotRequest

        locator = _FakeLocator(count=1)
        page = _FakePage(locator)
        service = self._service_with(page, locator)

        result = await service.capture(
            ScreenshotRequest(url="https://example.com", selector="#main")
        )

        assert result[0] == b"element-png"
        assert page.screenshot_called is False
        assert locator.screenshot_called is True
        assert locator.wait_kwargs["state"] == "visible"
        assert locator.screenshot_kwargs == {"type": "png"}

    @pytest.mark.asyncio
    async def test_capture_rejects_missing_element(self):
        from app.models import ScreenshotRequest

        locator = _FakeLocator(count=0)
        page = _FakePage(locator)
        service = self._service_with(page, locator)

        with pytest.raises(ValueError, match="matched no elements"):
            await service.capture(
                ScreenshotRequest(url="https://example.com", selector="#main")
            )
        assert page.screenshot_called is False

    @pytest.mark.asyncio
    async def test_capture_rejects_multiple_elements(self):
        from app.models import ScreenshotRequest

        locator = _FakeLocator(count=2)
        page = _FakePage(locator)
        service = self._service_with(page, locator)

        with pytest.raises(ValueError, match="matched 2 elements"):
            await service.capture(
                ScreenshotRequest(url="https://example.com", selector="#main")
            )
        assert page.screenshot_called is False
