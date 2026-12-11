"""Shared command surface for local capture and remote card operators."""
from functools import partial

from .card import service as hardware, scope
from .catalog import coverage, service as orders
from .intake import service as capture, index
from .intake.contracts import nonnegative, reject_fields
from .ledger.store import Store, trail
from .ledger.verify import inventory, verify
from .program import commissioning
from .replay import controller, reconcile
from .wire.contracts import body_for, encode_blocks
from .wire.reference import decode_with_layout, explain, vector_origin


def history(obj, data):
    reject_fields(data, ('after', 'count'))
    after = nonnegative(data.get('after', 0), 'after', 2 ** 63 - 1)
    limit = nonnegative(data.get('count', 50), 'count', 200)
    if limit == 0:
        raise ValueError('count must be positive')
    return trail(obj, after, limit)


def from_index(index, function, obj, data):
    return function(obj[index], data)


def publish(obj, data):
    return orders.publish(obj['orders'], obj['tapes'], data)


def cover(obj, data):
    return coverage.coverage(obj['orders'], obj['tapes'], data)


WRITES = {
    'feed': partial(from_index, 'tapes', capture.accept),
    'close': partial(from_index, 'tapes', capture.close),
    'order': publish,
    'commission': partial(from_index, 'cards', hardware.initialize),
    'load': controller.dispatch,
    'pulse': controller.execute,
    'rejoin': partial(from_index, 'cards', hardware.rejoin),
    'run-rejoin': controller.reattach,
}
READS = {
    'inspect': partial(from_index, 'tapes', capture.inspect),
    'tail': partial(from_index, 'tapes', capture.tail),
    'order-view': partial(from_index, 'orders', orders.view),
    'card-view': partial(from_index, 'cards', hardware.show),
    'run-view': controller.inspect,
    'run-plan': controller.plan_view,
    'trail': history,
    'tape-export': partial(from_index, 'tapes', index.contents),
    'tapes': partial(from_index, 'tapes', index.list_tapes),
    'feed-receipt': partial(from_index, 'tapes', index.receipt),
    'order-coverage': cover,
    'order-gaps': partial(from_index, 'orders', coverage.gaps),
    'orders': partial(from_index, 'orders', coverage.listing),
    'card-samples': partial(from_index, 'cards', scope.observations),
    'card-events': partial(from_index, 'cards', scope.events),
    'cards': partial(from_index, 'cards', scope.availability),
    'run-reconcile': reconcile.compare,
    'pulse-receipt': reconcile.lookup,
    'run-pending': reconcile.pending,
    'verify': verify,
    'inventory': inventory,
    'intake-report': partial(from_index, 'tapes', index.intake_report),
    'order-channels': partial(from_index, 'orders', coverage.order_channels),
    'order-source': partial(from_index, 'orders', coverage.locate_span),
    'card-utilization': partial(from_index, 'cards', scope.utilization),
    'card-buffer': partial(from_index, 'cards', scope.outstanding),
    'run-prefix': reconcile.delivery_range,
    'run-receipts': reconcile.signed_effects,

}


def encode_probe(data):
    fields = ('channel', 'tick', 'vector')
    reject_fields(data, fields, fields)
    return {'hex': encode_blocks(body_for(**data)).hex()}


def wire_layout(data):
    reject_fields(data, ('hex',), ('hex',))
    return explain(data['hex'])


def decode_probe(data):
    reject_fields(data, ('hex',), ('hex',))
    return decode_with_layout(data)


def vector_sources(data):
    reject_fields(data, ('hex',), ('hex',))
    return vector_origin(data)


TOOLS = {'vector-origin': vector_sources, 'decode': decode_probe, 'program-fences': commissioning.sample_fences,
         'reachability': commissioning.reachability, 'idle-budget': commissioning.idle_budget, 'encode': encode_probe, 'wire-layout': wire_layout, 'idle-preview': commissioning.interval,
         'program-preview': commissioning.evaluate, 'program-boundary': commissioning.locate}


class Console:
    def __init__(self, directory):
        self.store = Store(directory)

    def invoke(self, action, data):
        if not isinstance(data, dict):
            raise ValueError('request must be an object')
        if action in TOOLS:
            return TOOLS[action](data)
        if action in READS:
            return self.store.inspect(lambda obj: READS[action](obj, data))
        if action in WRITES:
            subject = next((data[field] for field in ('card', 'tape', 'job') if field in data), '-')
            return self.store.mutate(action, subject, lambda obj: WRITES[action](obj, data))
        raise ValueError('unknown action')
