import assert from 'node:assert/strict';
import test from 'node:test';
import { workbenchNoticePath, workbenchNoticeQuery } from '../src/wecomSession.ts';

const id = '70936ac2-b65b-4cb7-97b8-69c9c4c64aa0';
test('each person opens the notification through their own validated workspace', () => {
  for (const [kind, route] of [['training', 'training'], ['followup', 'followups']]) {
    const workbench_notice = workbenchNoticeQuery(new URLSearchParams({ [kind]: id }));
    assert.equal(workbenchNoticePath({entry_path:'/technician/wecom', workbench_notice}, 'technician'), '/' + route + '?notice=' + id);
    assert.equal(workbenchNoticePath({entry_path:'/technician/store/wecom', workbench_notice}, 'manager'), '/store/' + route + '?notice=' + id);
    assert.equal(workbenchNoticePath({entry_path:'/technician/store/wecom', workbench_notice}, 'technician'), undefined);
    assert.equal(workbenchNoticePath({entry_path:'/technician/wecom', workbench_notice}, 'manager'), undefined);
  }
});
test('unrecognized destinations, malformed delivery IDs and ambiguous notices cannot select a page', () => {
  for (const query of ['training=1','followup=https://example.invalid','other='+id,'training='+id+'&followup='+id,'training='+id+'&training='+id]) {
    assert.equal(workbenchNoticeQuery(new URLSearchParams(query)), undefined);
  }
  assert.equal(workbenchNoticePath({entry_path:'/technician/elsewhere',workbench_notice:'training='+id}, 'technician'), undefined);
});

test('a trial card returns only to the original manager entry and one UUID', () => {
  const workbench_notice = workbenchNoticeQuery(new URLSearchParams({trial:id}));
  assert.equal(workbenchNoticePath({entry_path:'/technician/store/wecom',workbench_notice}, 'manager'), '/store/learning-trial/'+id);
  assert.equal(workbenchNoticePath({entry_path:'/technician/wecom',workbench_notice}, 'technician'), undefined);
  assert.equal(workbenchNoticeQuery(new URLSearchParams('trial='+id+'&followup='+id)), undefined);
  assert.equal(workbenchNoticeQuery(new URLSearchParams('trial=external')), undefined);
});
