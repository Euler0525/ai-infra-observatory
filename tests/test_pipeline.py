import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector, newsletter = load('collect'), load('newsletter')


class CollectionTests(unittest.TestCase):
    def test_duplicate_versions_and_tracking_links(self):
        self.assertEqual(collector.canonical('https://arxiv.org/abs/2611.12345v2?utm_source=test'),
                         collector.canonical('https://arxiv.org/abs/2611.12345v1'))

    def test_keep_editorial_summary_and_discovery_date(self):
        old = {'id':'old','url':'https://example.org/paper','publishedAt':'2026-12-01','discoveredAt':'2026-12-02T00:00:00Z','curated':True,'summary':'中文核实摘要'}
        incoming = {**old,'id':'new','discoveredAt':'2026-12-08T00:00:00Z','curated':False,'summary':'raw excerpt'}
        self.assertEqual(collector.merge_articles([old],[incoming]),[old])

    def test_invalid_feed_reports_error_not_success(self):
        with patch.object(collector,'fetch',return_value='<html><body>Challenge</body></html>'):
            articles,status=collector.collect_source({'id':'test','kind':'feed','feed':'https://example.org'})
        self.assertEqual(articles,[])
        self.assertEqual(status['status'],'error')

    def test_rss_original_date_and_html_safety(self):
        xml='<rss><channel><item><title>GPU inference scheduling</title><link>https://example.org/a</link><pubDate>Mon, 07 Dec 2026 00:00:00 GMT</pubDate><description>&lt;b&gt;GPU inference&lt;/b&gt;</description></item></channel></rss>'
        with patch.object(collector,'fetch',return_value=xml):
            result=collector.feed_articles({'id':'test','name':'Test','type':'blog','feed':'https://example.org'})
        self.assertEqual(result[0]['publishedAt'],'2026-12-07')
        self.assertEqual(result[0]['summary'],'GPU inference')

    def test_undated_content_is_not_presented_as_today(self):
        self.assertIsNone(collector.make_article({'id':'test','name':'Test'},'GPU inference','https://example.org',''))

    def test_failed_source_preserves_existing_items(self):
        old={'id':'old','url':'https://example.org','publishedAt':'2026','discoveredAt':'2026-12-01T00:00:00Z'}
        self.assertEqual(collector.merge_articles([old],[]),[old])


class NewsletterTests(unittest.TestCase):
    def test_china_time_daily_boundary(self):
        a={'discoveredAt':'2026-12-07T01:00:00+00:00'}
        b={'discoveredAt':'2026-12-08T00:59:59+00:00'}
        c={'discoveredAt':'2026-12-08T01:00:00+00:00'}
        self.assertEqual(newsletter.select_articles([a,b,c],'2026-12-08'),[a,b])

    def test_email_escapes_untrusted_source_content(self):
        a={'source':'<script>','publishedAt':'2026-12-07','topics':['GPU'],'url':'https://example.org','title':'<img onerror=alert(1)>','summary':'A & B'}
        content=newsletter.render_email([a],'2026-12-08',{'siteUrl':'https://example.org/'})
        self.assertNotIn('<img',content)
        self.assertIn('&lt;img',content)
        self.assertIn('{{ unsubscribe }}',content)

    def test_already_sent_edition_never_sends_twice(self):
        with patch.object(newsletter,'api',return_value={'campaigns':[{'id':1,'name':'ai-infra-observatory-2026-12-08','status':'sent'}]}) as api:
            self.assertEqual(newsletter.deliver('2026-12-08','html','1','sender@example.org'),'duplicate')
            self.assertEqual(api.call_count,1)

    def test_draft_is_reused_after_interrupted_delivery(self):
        with patch.object(newsletter,'api',side_effect=[{'campaigns':[{'id':7,'name':'ai-infra-observatory-2026-12-08','status':'draft'}]},{}]) as api:
            newsletter.deliver('2026-12-08','html','1','sender@example.org')
            self.assertEqual(api.call_args.args,('emailCampaigns/7/sendNow','POST'))


if __name__=='__main__':
    unittest.main()
