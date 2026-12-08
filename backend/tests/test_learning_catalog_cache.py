from app.tutor import learning_catalog as catalog


def test_shared_catalog_refreshes_with_bank_manifest_and_asset_changes(tmp_path, monkeypatch):
    bank = tmp_path / 'bank.sqlite3'
    manifest = tmp_path / 'learning_curated.json'
    wal = tmp_path / 'bank.sqlite3-wal'
    assets = tmp_path / 'assets'
    assets.mkdir()
    picture = assets / 'sample.png'
    for path in (bank, manifest, picture):
        path.write_bytes(b'first')
    monkeypatch.setattr(catalog, 'CURATED_DATA', manifest)
    monkeypatch.setattr(catalog.geometry_assets, 'GEOMETRY_ASSETS', assets)

    calls = []

    def load(database):
        calls.append(database)
        return [{'id': 'item-1', 'source_id': 'source-1', 'type_code': '7103047', 'target_text': 'x+3=5',
                 'source_question_text': 'x+3=5', 'geometry_image': {'question_id': 'sample.png'}}], None

    monkeypatch.setattr(catalog, 'load_catalog', load)
    index, error = catalog.recommendation_index(bank)
    assert error is None
    assert catalog.recommendation_index(bank) == (index, None)
    assert calls == [bank]

    parameters = dict(source_text='2x=12', source_target='2x=12', type_code='7103047', mode='independent')
    seen_item = catalog.CatalogSelection(index, used_ids=['item-1']).choose(**parameters)[0]
    assert seen_item is None
    item, fresh, _ = catalog.CatalogSelection(index, used_ids=[]).choose(**parameters)
    assert item['id'] == 'item-1' and fresh
    item['geometry_image']['question_id'] = 'mutated'
    assert catalog.CatalogSelection(index, used_ids=[]).choose(**parameters)[0]['geometry_image']['question_id'] == 'sample.png'

    for path in (bank, wal, manifest, picture):
        path.write_bytes(b'second version')
        replaced, error = catalog.recommendation_index(bank)
        assert error is None and replaced is not index
        index = replaced
    assert len(calls) == 5


def test_transient_catalog_error_can_retry_same_generation(tmp_path, monkeypatch):
    bank = tmp_path / 'bank.sqlite3'
    bank.touch()
    attempts = iter([([], 'temporarily unavailable'), ([], None)])
    monkeypatch.setattr(catalog, 'load_catalog', lambda _bank: next(attempts))
    assert catalog.recommendation_index(bank) == (None, 'temporarily unavailable')
    updated, error = catalog.recommendation_index(bank)
    assert isinstance(updated, catalog.CatalogIndex) and error is None
