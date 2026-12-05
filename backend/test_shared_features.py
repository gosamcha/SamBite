import math
from unittest.mock import Mock,patch
import pytest
from fastapi import HTTPException
from embeddings import normalize_query,cache_key,cosine,embed,EmbeddingError
from content_jobs import check_creation_quota,reserve_call

def test_alias_and_type_boundaries():
    assert normalize_query('CAPGRAS')==normalize_query('카그라스 증후군')
    assert cache_key('빛 공해','interest')==cache_key('빛공해','interest')
    assert cache_key('빛공해','interest')!=cache_key('빛공해','discussion')

def test_cosine_boundaries():
    assert cosine([1,0],[1,0])==1
    assert cosine([1,0],[0,1])==0
    assert cosine([0,0],[0,0])==-1
    assert cosine([1],[1,0])==-1

def test_missing_key_does_not_fake_vectors(monkeypatch):
    monkeypatch.delenv('VOYAGE_API_KEY',raising=False)
    with pytest.raises(EmbeddingError):embed('test')

@pytest.mark.parametrize('vector',[[0.0]*512,[1.0]*511,[float('nan')]*512])
def test_invalid_provider_vectors_rejected(monkeypatch,vector):
    monkeypatch.setenv('VOYAGE_API_KEY','fake-test-key')
    response=Mock();response.json.return_value={'data':[{'embedding':vector}]}
    with patch('embeddings.httpx.post',return_value=response),pytest.raises(EmbeddingError):embed('test')

def test_provider_vector_normalized(monkeypatch):
    monkeypatch.setenv('VOYAGE_API_KEY','fake-test-key')
    response=Mock();response.json.return_value={'data':[{'embedding':[2.0]*512}]}
    with patch('embeddings.httpx.post',return_value=response) as request:
        vector=embed('교양 주제')
        assert len(vector)==512 and math.isclose(sum(x*x for x in vector),1)
        assert request.call_args.kwargs['json']['output_dimension']==512

def test_admin_generation_bypasses_app_count_limits():
    db=Mock()
    with patch('content_jobs.is_admin',return_value=True):
        check_creation_quota(db,1);db.execute.assert_not_called()
        reserve_call(db,1,'generation:generate')
        assert db.execute.call_count==1 and 'INSERT INTO' in db.execute.call_args.args[0]

def test_regular_creation_limits_also_protect_takeover():
    db=Mock();db.execute.return_value.fetchone.return_value={'total':15,'own':0}
    with patch('content_jobs.is_admin',return_value=False),pytest.raises(HTTPException) as error:
        check_creation_quota(db,2)
    assert error.value.status_code==429

def test_admin_discussion_keeps_usage_limit():
    db=Mock();db.execute.return_value.fetchone.return_value={'total':100,'own':0}
    with patch('content_jobs.is_admin',return_value=True),pytest.raises(HTTPException) as error:
        reserve_call(db,1,'discussion')
    assert error.value.status_code==429
