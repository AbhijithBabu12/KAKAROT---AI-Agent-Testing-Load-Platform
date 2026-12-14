from app.execution.credentials import CredentialResolver


def test_credential_resolver_reads_backend_dotenv_without_overriding_process_env(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("KAKAROT_TEST_ACCOUNT", raising=False)
    (tmp_path / ".env").write_text(
        'KAKAROT_TEST_ACCOUNT={"username":"alice","password":"test-only"}\n',
        encoding="utf-8",
    )

    resolved = CredentialResolver.resolve({"bidder_a": "env:KAKAROT_TEST_ACCOUNT"})

    assert resolved["bidder_a"].username == "alice"
    assert resolved["bidder_a"].password == "test-only"


def test_process_environment_takes_precedence_over_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("KAKAROT_TEST_ACCOUNT=from-dotenv\n", encoding="utf-8")
    monkeypatch.setenv("KAKAROT_TEST_ACCOUNT", "from-process")

    resolved = CredentialResolver.resolve({"account": "KAKAROT_TEST_ACCOUNT"})

    assert resolved["account"].token == "from-process"
