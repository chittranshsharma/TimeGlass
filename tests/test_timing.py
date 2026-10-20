from timeglass.demo import capture_demo
from timeglass.replay import replay


async def test_high_resolution_timings_and_legacy_absence() -> None:
    capsule = await capture_demo()
    assert all(action.duration_ms is not None and action.duration_ms > 0 for action in capsule.actions)
    result = await replay(capsule)
    assert result.duration_ms > 0
    legacy = capsule.actions[0].model_dump(exclude={"duration_ms", "elapsed_ms"})
    assert type(capsule.actions[0]).model_validate(legacy).duration_ms is None
