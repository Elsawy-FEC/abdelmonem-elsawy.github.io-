import unittest, os
from unittest.mock import patch
import build

class UpdateTest(unittest.TestCase):
    @patch.dict(os.environ,{'ELSEVIER_API_KEY':'test','SERPAPI_KEY':'test'})
    def test_refresh(self):
        def sample(url,headers=None):
            if 'orcid.org' in url:
                return {'group':[{'external-ids':{'external-id':[{'external-id-type':'doi','external-id-value':'https://doi.org/10.1234/ABC','external-id-relationship':'self'}]}}]}
            if 'search/scopus' in url:
                return {'search-results':{'entry':[{'prism:doi':'10.1234/abc'}],'opensearch:totalResults':'1'}}
            if 'crossref' in url:
                return {'message':{'DOI':'10.1234/abc','title':['Test'],'type':'journal-article','published':{'date-parts':[[2025]]},'container-title':['Journal'],'ISSN':['1234-5678'],'is-referenced-by-count':7}}
            if 'serial/title' in url:
                return {'serial-metadata-response':{'entry':[{'source-id':'123','citeScoreYearInfoList':{'citeScoreCurrentMetricYear':'2025','citeScoreCurrentMetric':'8.5','citeScoreTracker':'999'},'SJRList':{'SJR':[{'@year':'2024','$':'1.2'}]}}]}}
            if 'serpapi' in url:
                return {'cited_by':{'table':[{k:{'all':v}} for k,v in zip(['citations','h_index','i10_index'],[299,5,6])]}}
            raise AssertionError()
        data=dict(works={},status={},journals={},scholar={})
        with patch('build.fetch',sample):
            build.refresh(data)
            build.refresh(data)
        self.assertEqual(len(data['works']),1)
        self.assertEqual(data['works']['10.1234/abc']['citations'],7)
        self.assertEqual(data['scholar']['citations'],299)
        self.assertEqual(data['journals']['1234-5678']['years'],{'2024':{'SJR':1.2},'2025':{'CiteScore':8.5}})
        old=repr(data)
        with patch('build.fetch',side_effect=TimeoutError),patch('builtins.print'):
            build.refresh(data)
        self.assertEqual(repr(data),old)
