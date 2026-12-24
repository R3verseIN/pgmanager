from backend.services.pgbouncer import BASE_RULES, render_hba


def test_hba_has_no_users_by_default():
    hba = render_hba([])
    assert hba.startswith(BASE_RULES)
    assert hba.endswith(
        "host all all ::0/0 reject\n"
    )


def test_hba_allows_each_user_from_any_ip():
    hba = render_hba([("alice", "appdb"), ("bob", "otherdb")])
    assert "host appdb alice 0.0.0.0/0 scram-sha-256" in hba
    assert "host appdb alice ::0/0 scram-sha-256" in hba
    assert "host otherdb bob 0.0.0.0/0 scram-sha-256" in hba
    assert "host otherdb bob ::0/0 scram-sha-256" in hba


def test_hba_ends_with_catch_all_reject():
    hba = render_hba([("alice", "appdb")])
    assert hba.rstrip().endswith(
        "host all all 0.0.0.0/0 reject\nhost all all ::0/0 reject"
    )
