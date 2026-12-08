

def test_a_tailnet_address_and_a_rebound_name_are_told_apart() -> None:
    from studio_mac.api.security import host_allowed

    assert host_allowed("100.64.0.42:8189")
    assert host_allowed("[fd7a:115c:a1e0::1]:8189")
    assert host_allowed("my-mac.tail0000.ts.net:8189")
    assert host_allowed("127.0.0.1:8189")
    assert not host_allowed("evil.test")
    assert not host_allowed("8.8.8.8:8189")
    assert not host_allowed("10.0.1.20:8189")
