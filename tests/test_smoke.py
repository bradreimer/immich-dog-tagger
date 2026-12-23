from immich_dog_tagger.version import get_version


def test_package_reports_a_version():
    assert get_version()
