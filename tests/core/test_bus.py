import asyncio
import pytest
from agora.core.bus import EventBus
from agora.core.events import Post


def make_post(seq):
    return Post(author="A", content="c", agent_id=1, seq=seq)


async def test_subscriber_receives_published_event():
    bus = EventBus()
    q = bus.subscribe()
    await bus.publish(make_post(1))
    got = await asyncio.wait_for(q.get(), timeout=1)
    assert got.seq == 1


async def test_each_subscriber_gets_own_copy():
    bus = EventBus()
    q1 = bus.subscribe()
    q2 = bus.subscribe()
    await bus.publish(make_post(7))
    got1 = await asyncio.wait_for(q1.get(), timeout=1)
    got2 = await asyncio.wait_for(q2.get(), timeout=1)
    assert got1.seq == 7
    assert got2.seq == 7


async def test_delivery_preserves_order():
    bus = EventBus()
    q = bus.subscribe()
    for i in range(3):
        await bus.publish(make_post(i))
    seqs = [(await q.get()).seq for _ in range(3)]
    assert seqs == [0, 1, 2]


async def test_unsubscribe_stops_delivery():
    bus = EventBus()
    q = bus.subscribe()
    bus.unsubscribe(q)
    await bus.publish(make_post(1))
    assert q.empty()
