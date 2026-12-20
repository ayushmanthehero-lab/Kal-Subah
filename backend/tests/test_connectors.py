"""Public connector regressions using representative HTML, not captured pages.

The shapes come from public listing observations (MAMS dated rows/pagination;
Delhi Upload Date labels and wrapper URLs). Wrapper variants are controlled
security fixtures, not a claim of byte-level live validation. No live DNS,
network, AWS or school approval is required to run these tests.
"""
import hashlib
import html
import unittest
from datetime import date
from unittest.mock import Mock, patch

from kal_subah.acquisition import Download, FetchError
from kal_subah.connectors import collect_listing, resolve_document_url
from kal_subah.settings import Settings


MAMS = "https://agrasenschool.com/e_circular.php"
DOE = "https://www.edudel.nic.in/mis/misadmin/frmCircular.aspx"
WRAPPER = "https://www.edudel.nic.in/mis/misadmin/frmCircular_pdf_File.aspx?id=notice-one"
TODAY = date(2026, 12, 14)


def response(url, body, content_type="text/html"):
    raw = body.encode() if isinstance(body, str) else body
    return Download(url, raw, content_type, hashlib.sha256(raw).hexdigest())


def fake_fetch(pages):
    def get(url, source, settings):
        if url not in pages:
            raise AssertionError("Unexpected external request: " + url)
        value = pages[url]
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, Download) else response(url, value)
    return Mock(side_effect=get)


def school_source(**extra):
    return {"url": MAMS, "allowed_hosts": ["agrasenschool.com", "www.agrasenschool.com"],
            "connector_type": "mams", "link_pattern": "/admin/uploads/circulars/|/upload/circulars/",
            "lookback_days": 90, "max_listing_pages": 10, "max_discovered_documents": 40, **extra}


def authority_source(**extra):
    return {"url": DOE, "allowed_hosts": ["www.edudel.nic.in", "edudel.nic.in", "it.delhigovt.nic.in"],
            "connector_type": "delhi_doe", "link_pattern": "school branch|holiday|exam",
            "lookback_days": 90, "max_listing_pages": 1, "max_discovered_documents": 40, **extra}


def row(position, published="18-11-2026", name=None, href=None):
    return (f'<tr><td>{position}</td><td>{html.escape(name or "Circular " + str(position))}</td>'
            f'<td>{published}</td><td><a href="{href or "/admin/uploads/circulars/notice-" + str(position) + ".pdf"}">'
            '<span>View</span></a></td></tr>')


def school_page(rows, *, page=1, total=1, pages=1, links=None):
    navigation = links if links is not None else (
        f'<a href="?page={page-1}">Previous</a>'
        + "".join(f'<a href="?page={i}">{i}</a>' for i in range(1, pages + 1))
        + f'<a href="?page={page+1}">Next</a>')
    return ('<!doctype html><html><body><h1>E-Circular</h1><table>'
            '<tr><th>S.No.</th><th>Name</th><th>Date</th><th>Action</th></tr>'
            + "".join(rows) + '</table>'
            + f'<p>Total Records: {total} | Page {page} of {pages}</p>' + navigation + '</body></html>')


def authority_link(href=WRAPPER, title="Resumption of physical classes @ School Branch", published="17-11-2026"):
    return f'<a href="{href}"><span>{html.escape(title)}</span>(File Type -PDF, Upload Date - {published})</a>'


class MamsConnectorTests(unittest.TestCase):
    def test_traverses_all_advertised_pages_then_filters_publication_window(self):
        # A recent entry on a later page must still be discovered; there is no
        # blind "first old date means everything below is old" assumption.
        fetch = fake_fetch({MAMS: school_page([row(1)], total=3, pages=3),
                            MAMS + "?page=2": school_page([row(2, "11-09-2026")], page=2, total=3, pages=3),
                            MAMS + "?page=3": school_page([row(3, "13-12-2026")], page=3, total=3, pages=3)})
        result = collect_listing(school_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(result.document_urls, ["https://agrasenschool.com/admin/uploads/circulars/notice-1.pdf",
                                                "https://agrasenschool.com/admin/uploads/circulars/notice-3.pdf"])
        self.assertEqual(result.discovered_count, 3)
        self.assertEqual(result.excluded_count, 1)
        self.assertEqual(result.selected_count, 2)
        self.assertEqual(result.oldest_listing_date, "2026-09-11")
        self.assertEqual(result.window_start, "2026-09-16")
        self.assertEqual(result.checked_pages, [MAMS, MAMS + "?page=2", MAMS + "?page=3"])
        self.assertEqual([call.args[0] for call in fetch.call_args_list], result.checked_pages + [MAMS])
        self.assertIn("Older still-effective instructions", result.coverage_note)
        self.assertEqual(result.listing_scope, "public_archive")

    def test_actual_boundary_previous_zero_and_next_after_last_are_not_requested(self):
        fetch = fake_fetch({MAMS: school_page([row(1)])})
        result = collect_listing(school_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(len(result.document_urls), 1)
        fetch.assert_called_once()

    def test_window_boundary_is_inclusive_and_quiet_window_is_explicit(self):
        fetch = fake_fetch({MAMS: school_page([row(1, "16-09-2026"), row(2, "15-09-2026")], total=2)})
        result = collect_listing(school_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(len(result.document_urls), 1)
        quiet = collect_listing(school_source(lookback_days=7), Settings(), fetch, today=TODAY)
        self.assertEqual(quiet.document_urls, [])
        self.assertEqual(quiet.discovered_count, 2)
        self.assertEqual(quiet.excluded_count, 2)

    def test_old_and_new_official_document_folders_are_supported(self):
        fetch = fake_fetch({MAMS: school_page([row(1, href="/upload/circulars/old.pdf"), row(2)], total=2)})
        result = collect_listing(school_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(len(result.document_urls), 2)
        self.assertIn("https://agrasenschool.com/upload/circulars/old.pdf", result.document_urls)

    def test_page_limit_cannot_silently_truncate(self):
        fetch = fake_fetch({MAMS: school_page([row(1)], total=2, pages=2)})
        with self.assertRaisesRegex(FetchError, "page limit"):
            collect_listing(school_source(max_listing_pages=1), Settings(), fetch, today=TODAY)
        fetch.assert_called_once()

    def test_document_limit_cannot_silently_truncate(self):
        fetch = fake_fetch({MAMS: school_page([row(1), row(2)], total=2)})
        with self.assertRaisesRegex(FetchError, "max_discovered_documents"):
            collect_listing(school_source(max_discovered_documents=1), Settings(), fetch, today=TODAY)

    def test_missing_advertised_page_link_is_an_error(self):
        fetch = fake_fetch({MAMS: school_page([row(1)], total=2, pages=2, links='<a href="?page=1">1</a>')})
        with self.assertRaisesRegex(FetchError, "omits an advertised page"):
            collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_failed_later_page_invalidates_the_whole_check(self):
        fetch = fake_fetch({MAMS: school_page([row(1)], total=2, pages=2),
                            MAMS + "?page=2": FetchError("Source returned HTTP 503")})
        with self.assertRaisesRegex(FetchError, "503"):
            collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_wrong_page_or_changed_total_is_not_accepted(self):
        for later in [school_page([row(2)], page=1, total=2, pages=2),
                      school_page([row(2)], page=2, total=3, pages=2)]:
            fetch = fake_fetch({MAMS: school_page([row(1)], total=2, pages=2), MAMS + "?page=2": later})
            with self.subTest(later=later), self.assertRaisesRegex(FetchError, "changed or returned the wrong page"):
                collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_missing_and_repeated_rows_are_not_counted_as_complete(self):
        for rows in ([row(1)], [row(1), row(3)], [row(1), row(1)]):
            fetch = fake_fetch({MAMS: school_page(rows, total=2)})
            with self.subTest(rows=rows), self.assertRaises(FetchError):
                collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_initial_listing_change_is_detected_after_pagination(self):
        before = school_page([row(1)], total=2, pages=2)
        after = school_page([row(1, "14-12-2026", name="New closure")], total=2, pages=2)
        fetch = fake_fetch({MAMS: [before, after],
                            MAMS + "?page=2": school_page([row(2)], page=2, total=2, pages=2)})
        with self.assertRaisesRegex(FetchError, "changed during pagination"):
            collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_random_navigation_html_does_not_look_like_archive_change(self):
        before = school_page([row(1)], total=2, pages=2)
        after = before.replace("<h1>", '<p>Unrelated request token changed</p><h1>')
        fetch = fake_fetch({MAMS: [before, after],
                            MAMS + "?page=2": school_page([row(2)], page=2, total=2, pages=2)})
        result = collect_listing(school_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(len(result.document_urls), 2)

    def test_missing_dates_bad_dates_and_missing_footer_fail_closed(self):
        for document in [school_page([row(1, "not available")]),
                         school_page([row(1, "31-11-2026")]),
                         '<table>' + row(1) + '</table>']:
            with self.subTest(document=document), self.assertRaises(FetchError):
                collect_listing(school_source(), Settings(), fake_fetch({MAMS: document}), today=TODAY)

    def test_non_registered_pagination_and_pdf_hosts_are_never_fetched(self):
        documents = [school_page([row(1)], total=2, pages=2,
                                 links='<a href="https://evil.example/e_circular.php?page=2">2</a>'),
                     school_page([row(1, href="https://evil.example/admin/uploads/circulars/fake.pdf")])]
        for document in documents:
            fetch = fake_fetch({MAMS: document})
            with self.subTest(document=document), self.assertRaisesRegex(FetchError, "not registered"):
                collect_listing(school_source(), Settings(), fetch, today=TODAY)
            fetch.assert_called_once()

    def test_conflicting_dates_for_the_same_pdf_are_not_deduplicated_arbitrarily(self):
        document = school_page([row(1, href="/upload/circulars/same.pdf"),
                                row(2, "11-09-2026", href="/upload/circulars/same.pdf")], total=2)
        with self.assertRaisesRegex(FetchError, "different publication dates"):
            collect_listing(school_source(), Settings(), fake_fetch({MAMS: document}), today=TODAY)

    def test_duplicate_links_with_identical_dates_share_one_document(self):
        document = school_page([row(1, href="/upload/circulars/same.pdf"),
                                row(2, href="/upload/circulars/same.pdf")], total=2)
        result = collect_listing(school_source(), Settings(), fake_fetch({MAMS: document}), today=TODAY)
        self.assertEqual(result.discovered_count, 1)
        self.assertEqual(result.selected_count, 1)

    def test_cannot_start_at_an_arbitrary_later_page(self):
        url = MAMS + "?page=2"
        fetch = fake_fetch({url: school_page([row(2)], page=2, total=2, pages=2)})
        with self.assertRaisesRegex(FetchError, "start at page 1"):
            collect_listing(school_source(url=url), Settings(), fetch, today=TODAY)


class DelhiConnectorTests(unittest.TestCase):
    def test_relevant_recent_labels_resolve_to_original_and_report_limited_scope(self):
        older = WRAPPER.replace("one", "old")
        other = WRAPPER.replace("one", "recruitment")
        page = (authority_link() + authority_link(older, published="01-08-2026")
                + authority_link(other, title="Appointment of staff @ E-IV Branch"))
        pdf = "https://www.edudel.nic.in/upload/notice.pdf"
        fetch = fake_fetch({DOE: page, WRAPPER: '<iframe src="/upload/notice.pdf#page=1"></iframe>'})
        result = collect_listing(authority_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(result.document_urls, [pdf])
        self.assertEqual(result.discovered_count, 3)
        self.assertEqual(result.excluded_count, 2)
        self.assertEqual(result.listing_scope, "public_index")
        self.assertIn("not the full 90-day archive", result.coverage_note)
        self.assertIn("Authenticated", result.coverage_note)
        self.assertEqual(result.oldest_listing_date, "2026-08-01")
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [DOE, WRAPPER])

    def test_upload_date_is_used_instead_of_an_old_date_in_the_subject(self):
        page = authority_link(title="Holiday dated 01-01-2024 corrected", published="13-12-2026")
        fetch = fake_fetch({DOE: page, WRAPPER: '<embed src="/upload/current.pdf" type="application/pdf">'})
        result = collect_listing(authority_source(), Settings(), fetch, today=TODAY)
        self.assertEqual(result.oldest_listing_date, "2026-12-13")
        self.assertEqual(len(result.document_urls), 1)

    def test_new_interactive_or_url_pagination_requires_adapter_review(self):
        for extra in ['<a href="frmCircular.aspx?page=2">Next</a>',
                      '<a href="javascript:__doPostBack(\'Page\',\'Next\')">Next</a>']:
            fetch = fake_fetch({DOE: authority_link() + extra})
            with self.subTest(extra=extra), self.assertRaisesRegex(FetchError, "pagination"):
                collect_listing(authority_source(), Settings(), fetch, today=TODAY)

    def test_login_or_changed_layout_never_becomes_an_empty_success(self):
        for page in ['<h1>Please log in</h1>', '<a href="' + WRAPPER + '">School Branch</a>']:
            with self.subTest(page=page), self.assertRaises(FetchError):
                collect_listing(authority_source(), Settings(), fake_fetch({DOE: page}), today=TODAY)

    def test_wrapper_failure_stops_the_whole_listing_check(self):
        fetch = fake_fetch({DOE: authority_link(), WRAPPER: '<p>Document temporarily unavailable</p>'})
        with self.assertRaisesRegex(FetchError, "exactly one"):
            collect_listing(authority_source(), Settings(), fetch, today=TODAY)


class WrapperAndGenericSecurityTests(unittest.TestCase):
    def test_standard_inert_wrapper_variants_resolve_without_fetching_scripts(self):
        cases = ['<iframe src="/upload/a.pdf#view=FitH"></iframe>',
                 '<object type="application/pdf" data="/upload/a.pdf"></object>',
                 '<embed type="application/pdf" src="/upload/a.pdf">',
                 '<a href="/upload/a.pdf">Download circular</a>',
                 '<iframe src="/upload/a.pdf"></iframe><a href="/upload/a.pdf">Download</a>']
        for markup in cases:
            fetch = fake_fetch({WRAPPER: markup + '<script>fetch("https://evil.example/")</script>'})
            with self.subTest(markup=markup):
                actual = resolve_document_url(WRAPPER, authority_source(), Settings(), fetch)
                self.assertEqual(actual, "https://www.edudel.nic.in/upload/a.pdf")
                fetch.assert_called_once()

    def test_pdf_response_at_an_aspx_url_is_supported(self):
        fetch = fake_fetch({WRAPPER: response(WRAPPER, b"%PDF-synthetic fixture", "application/pdf")})
        self.assertEqual(resolve_document_url(WRAPPER, authority_source(), Settings(), fetch), WRAPPER)

    def test_registered_nested_wrapper_and_html_base_are_supported(self):
        inner = "https://www.edudel.nic.in/viewer/document.aspx"
        fetch = fake_fetch({WRAPPER: '<iframe src="/viewer/document.aspx"></iframe>',
                            inner: '<base href="/upload/"><object data="a.pdf"></object>'})
        self.assertEqual(resolve_document_url(WRAPPER, authority_source(), Settings(), fetch),
                         "https://www.edudel.nic.in/upload/a.pdf")

    def test_ambiguous_originals_javascript_only_viewers_and_loops_fail_closed(self):
        cases = ['<a href="/upload/a.pdf">A</a><a href="/upload/b.pdf">B</a>',
                 '<script>window.location="/upload/a.pdf";</script>',
                 '<iframe src="' + WRAPPER + '"></iframe>']
        for markup in cases:
            with self.subTest(markup=markup), self.assertRaises(FetchError):
                resolve_document_url(WRAPPER, authority_source(), Settings(), fake_fetch({WRAPPER: markup}))

    def test_embed_base_and_final_redirect_cannot_escape_allowed_hosts(self):
        cases = ['<iframe src="http://www.edudel.nic.in/a.pdf"></iframe>',
                 '<iframe src="https://169.254.169.254/latest/meta-data/"></iframe>',
                 '<iframe src="https://evil.example/a.pdf"></iframe>',
                 '<base href="https://evil.example/"><a href="a.pdf">Original</a>',
                 response("https://evil.example/a.pdf", b"%PDF-test", "application/pdf")]
        for markup in cases:
            fetch = fake_fetch({WRAPPER: markup})
            with self.subTest(markup=markup), self.assertRaises(FetchError):
                resolve_document_url(WRAPPER, authority_source(), Settings(), fetch)
            fetch.assert_called_once()

    def test_same_host_nested_wrapper_chain_is_bounded(self):
        urls = [f"https://www.edudel.nic.in/viewer/{i}.aspx" for i in range(5)]
        pages = {url: f'<iframe src="{urls[i+1]}"></iframe>' for i, url in enumerate(urls[:-1])}
        pages[urls[-1]] = '<iframe src="/upload/a.pdf"></iframe>'
        fetch = fake_fetch(pages)
        with self.assertRaisesRegex(FetchError, "depth limit"):
            resolve_document_url(urls[0], authority_source(), Settings(), fetch)
        self.assertEqual(fetch.call_count, 3)

    def test_generic_explicit_listing_remains_supported_and_reports_no_date_window(self):
        source = school_source(connector_type="generic", link_pattern=".pdf")
        fetch = fake_fetch({MAMS: '<a href="/notices/a.pdf">Notice</a><a href="/notices/a.pdf">Duplicate</a>'})
        result = collect_listing(source, Settings(), fetch, today=TODAY)
        self.assertEqual(result.document_urls, ["https://agrasenschool.com/notices/a.pdf"])
        self.assertIsNone(result.window_start)
        self.assertIsNone(result.oldest_listing_date)
        self.assertEqual(result.listing_scope, "configured_listing")
        self.assertNotIn("document_urls", result.source_metadata())
        self.assertEqual(len(result.listing_sha256), 64)

    def test_generic_matching_foreign_link_is_not_silently_skipped(self):
        source = school_source(connector_type="generic", link_pattern=".pdf")
        fetch = fake_fetch({MAMS: '<a href="/a.pdf">A</a><a href="https://evil.example/b.pdf">B</a>'})
        with self.assertRaisesRegex(FetchError, "not registered"):
            collect_listing(source, Settings(), fetch, today=TODAY)

    def test_single_pdf_cannot_be_a_notice_listing(self):
        fetch = fake_fetch({MAMS: response(MAMS, b"%PDF-test", "application/pdf")})
        with self.assertRaisesRegex(FetchError, "listing page"):
            collect_listing(school_source(), Settings(), fetch, today=TODAY)

    def test_bounds_and_expired_discovery_budget_fail_before_fetch(self):
        for changes in [{"max_listing_pages": True}, {"max_listing_pages": 21},
                        {"max_discovered_documents": 201}, {"lookback_days": 0},
                        {"link_pattern": ""}, {"connector_type": "unknown"}]:
            fetch = Mock()
            with self.subTest(changes=changes), self.assertRaises(FetchError):
                collect_listing(school_source(**changes), Settings(), fetch, today=TODAY)
            fetch.assert_not_called()
        fetch = Mock()
        with self.assertRaisesRegex(FetchError, "time budget"):
            collect_listing(school_source(), Settings(), fetch, today=TODAY, max_seconds=0)
        fetch.assert_not_called()

    def test_aggregate_wrapper_downloads_and_malformed_nesting_are_bounded(self):
        pages = {DOE: authority_link(), WRAPPER: '<iframe src="/upload/a.pdf"></iframe>'}
        with patch("kal_subah.connectors.MAX_DISCOVERY_BYTES", 20), self.assertRaisesRegex(FetchError, "byte budget"):
            collect_listing(authority_source(), Settings(), fake_fetch(pages), today=TODAY)
        malicious = '<table>' + '<tr>' * 33 + '<td>notice</td>'
        with self.assertRaisesRegex(FetchError, "nesting"):
            collect_listing(school_source(), Settings(), fake_fetch({MAMS: malicious}), today=TODAY)


if __name__ == "__main__":
    unittest.main()



def test_pipeline_indexes_older_entries_after_recent_entries():
    listing=school_page([row(1,"01-01-2025"),row(2,"14-12-2026")],total=2)
    report=collect_listing(school_source(max_discovered_documents=1),Settings(),fake_fetch({MAMS:listing}),
                           today=TODAY,pipeline=True)
    assert report.recent_count==1
    assert report.selected_count==2
    assert report.document_urls[0].endswith("notice-2.pdf")
    assert report.window_start=="2025-01-01"

def test_matching_mams_rows_preserve_distinct_links():
    listing = school_page([row(1,name="Circular 54"),row(2,name="Circular 54"),
                           row(3,published="19-11-2026",name="Circular 54")],total=3)
    report = collect_listing(school_source(), Settings(), fetch=fake_fetch({MAMS:listing}),
                             today=TODAY, pipeline=True)
    a,b,c = ["https://agrasenschool.com/admin/uploads/circulars/notice-"+str(i)+".pdf" for i in range(1,4)]
    assert set(report.document_urls)=={a,b,c}
    assert report.alternate_rows=={a:[b],b:[a]}
    assert "alternate_rows" not in report.source_metadata()
