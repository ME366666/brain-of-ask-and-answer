from backend.app import identity


def test_context_is_scoped_and_current(client, monkeypatch):
    result = client.post('/api/chat', json={'kb_id':'hr', 'question':'年假提前几天申请？'}).json()
    url = f"/api/citations/{result['request_id']}/1"
    cite = client.get(url).json()
    assert 'passages' not in cite
    target = url+'?context=true'
    rows = client.get(target).json()['passages']
    assert cite in rows and len(rows) <= 7
    assert all((c['doc_id'], c['kb_id'], c['tenant_id']) ==
               (cite['doc_id'], 'hr', 'demo') for c in rows)
    assert client.get(target, headers={'Authorization':'Bearer demo-bob'}).status_code == 404
    assert client.get(target, headers={'Authorization':'Bearer demo-other'}).status_code == 404
    from backend.app.ai import local
    changed = [c.model_copy(update={'text':'变更'}) for c in local.corpus()]
    monkeypatch.setattr(local, 'corpus', lambda: changed)
    assert client.get(target).status_code == 409
    monkeypatch.setitem(identity.DEMO, 'demo-alice', identity.DEMO['demo-alice'].model_copy(update={'kb_ids':[]}))
    assert client.get(target).status_code == 404


def test_comment_update_and_isolation(client):
    result = client.post('/api/chat', json={'kb_id':'hr', 'question':'年假提前几天申请？'}).json()
    request = f"/api/requests/{result['request_id']}/feedback"
    history = f"/api/sessions/{result['session_id']}/messages"
    for rating in ['down','up']:
        data = dict(rating=rating, comment='意见'+rating)
        assert client.put(request, json=data).json() == data
        row, = client.get(history).json()
        assert row['comment'] == data['comment'] and row['rating'] == rating
    assert client.put(request, json=dict(rating='up',comment='a'*501)).status_code == 422
    bob = {'Authorization':'Bearer demo-bob'}
    assert client.get(history, headers=bob).status_code == 404
    assert client.put(request, headers=bob, json=data).status_code == 404
