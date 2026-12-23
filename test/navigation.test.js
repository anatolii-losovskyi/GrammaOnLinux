import assert from 'node:assert/strict';
import test from 'node:test';
import { mayNavigate } from '../navigation.js';

const HOME = 'https://app.grammarly.com/';

test('Grammarly and its sign-in pages open in the window', () => {
  assert.ok(mayNavigate(HOME, 'https://www.grammarly.com/signin'));
  assert.ok(mayNavigate(HOME, 'https://accounts.google.com/o/oauth2'));
  assert.ok(mayNavigate('https://accounts.google.com/', HOME));
});

test('other sites do not', () => {
  for (const url of ['https://example.com/', 'https://grammarly.com.example.com/', 'https://evilgrammarly.com/', 'http://app.grammarly.com/', 'file:///etc/passwd', 'javascript:alert(1)', 'nonsense']) {
    assert.ok(!mayNavigate(HOME, url), url);
  }
});

test('a company sign-in page may continue on its own site only', () => {
  assert.ok(mayNavigate('https://sso.company.com/login', 'https://sso.company.com/code'));
  assert.ok(!mayNavigate('https://sso.company.com/login', 'https://example.com/'));
});
