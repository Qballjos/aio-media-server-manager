import test from 'node:test'
import assert from 'node:assert/strict'
import { openvpnNeedsLogin } from '../src/vpnLogin.js'

test('detects a bare auth-user-pass', () => {
  assert.equal(openvpnNeedsLogin('client\nremote a 1194\nauth-user-pass\n'), true)
  assert.equal(openvpnNeedsLogin('client\nauth-user-pass # prompt\n'), true)
})

test('a file or inline login needs nothing more', () => {
  assert.equal(openvpnNeedsLogin('client\nauth-user-pass login.txt\n'), false)
  assert.equal(openvpnNeedsLogin('auth-user-pass\n<auth-user-pass>\nu\np\n</auth-user-pass>\n'), false)
  assert.equal(openvpnNeedsLogin('client\n<ca>\nauth-user-pass\n</ca>\n'), false)
  assert.equal(openvpnNeedsLogin('[Interface]\nPrivateKey = x\n'), false)
})
