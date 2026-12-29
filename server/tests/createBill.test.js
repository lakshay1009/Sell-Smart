import { test, before, beforeEach, after } from 'node:test'
import assert from 'node:assert/strict'
import mongoose from 'mongoose'
import { MongoMemoryReplSet } from 'mongodb-memory-server'

import Product from '../models/Product.js'
import Sale from '../models/Sale.js'
import Udhaari from '../models/Udhaari.js'
import { createBill, BillError } from '../services/createBill.js'

const userId = 'test-shop'
const ROUNDS = 50
let replSet

// ── Temporary database ─────────────────────────────
// Only ever connects to the in-memory server started here. It never reads
// MONGO_URI or .env, and does not import index.js (which connects on load).
before(async () => {
  replSet = await MongoMemoryReplSet.create({ replSet: { count: 1, storageEngine: 'wiredTiger' } })
  const uri = replSet.getUri('sellsmart-test')
  assert.match(uri, /^mongodb:\/\/127\.0\.0\.1:/, 'tests must use the local temporary database')
  await mongoose.connect(uri)
  await Promise.all([Product.init(), Sale.init(), Udhaari.init()])
})

after(async () => {
  await mongoose.disconnect()
  await replSet?.stop()
})

const clearDb = () => Promise.all([Product.deleteMany({}), Sale.deleteMany({}), Udhaari.deleteMany({})])
beforeEach(clearDb)

// ── Helpers ────────────────────────────────────────
const addProduct = (name, stock) => Product.create({ name, stock, sellingPrice: 10, userId })
const stockOf = async (product) => (await Product.findById(product._id)).stock
const line = (product, qty) => ({ productId: String(product._id), qty, sellingPrice: 10 })
const bill = (items, extra = { isPaid: true }) => ({ customerName: 'Ramesh', items, date: '2026-01-15', ...extra })

// Make the first two product reads wait for each other, so both bills have read
// the stock before either one writes it. The timeout stops the test hanging, and
// the returned check fails the test if the reads did not really overlap.
function overlapFirstTwoReads(t) {
  const realExec = mongoose.Query.prototype.exec
  let reads = 0
  let timedOut = false
  let release
  const bothRead = new Promise(resolve => { release = resolve })

  t.mock.method(mongoose.Query.prototype, 'exec', async function (...args) {
    const result = await realExec.apply(this, args)
    if (this.model === Product && this.op === 'findOne' && reads < 2) {
      reads += 1
      if (reads === 2) release()
      const timer = setTimeout(() => { timedOut = true; release() }, 1000)
      await bothRead
      clearTimeout(timer)
    }
    return result
  })
  return () => assert.ok(reads === 2 && !timedOut, 'the two bills did not overlap')
}

// Send two identical bills at once and describe what happened
async function twoBillsAtOnce(stock, qty) {
  const product = await addProduct('Soap', stock)
  const results = await Promise.allSettled([
    createBill(userId, bill([line(product, qty)])),
    createBill(userId, bill([line(product, qty)])),
  ])
  const rejected = results.filter(r => r.status === 'rejected')
  for (const r of rejected) {
    // Only an out-of-stock refusal counts as a rejection, not a crash
    if (!(r.reason instanceof BillError)) throw r.reason
    assert.match(r.reason.message, /Insufficient stock/)
  }
  return {
    succeeded: results.length - rejected.length,
    rejected: rejected.length,
    savedBills: await Sale.countDocuments({ userId }),
    stock: await stockOf(product),
  }
}

// Repeat without controlling the timing and list the rounds that went wrong
async function wrongRounds(stock, qty, expected) {
  const wrong = []
  for (let i = 0; i < ROUNDS; i++) {
    await clearDb()
    const actual = JSON.stringify(await twoBillsAtOnce(stock, qty))
    if (actual !== JSON.stringify(expected)) wrong.push(actual)
  }
  return wrong
}

const bothFit = { succeeded: 2, rejected: 0, savedBills: 2, stock: 4 }
const onlyOneFits = { succeeded: 1, rejected: 1, savedBills: 1, stock: 1 }

// ── Case 1 ─────────────────────────────────────────
test('case 1 (forced overlap): stock 10, two bills of 3 leave stock 4', async (t) => {
  const assertOverlapped = overlapFirstTwoReads(t)
  assert.deepEqual(await twoBillsAtOnce(10, 3), bothFit)
  assertOverlapped()
})

test(`case 1 (natural timing, ${ROUNDS} rounds): stock 10, two bills of 3 leave stock 4`, async () => {
  const wrong = await wrongRounds(10, 3, bothFit)
  assert.equal(wrong.length, 0, `${wrong.length} of ${ROUNDS} rounds were wrong, e.g. ${wrong[0]}`)
})

// ── Case 2 ─────────────────────────────────────────
test('case 2 (forced overlap): stock 5, two bills of 4 give one success and one rejection', async (t) => {
  const assertOverlapped = overlapFirstTwoReads(t)
  assert.deepEqual(await twoBillsAtOnce(5, 4), onlyOneFits)
  assertOverlapped()
})

test(`case 2 (natural timing, ${ROUNDS} rounds): stock 5, two bills of 4 give one success and one rejection`, async () => {
  const wrong = await wrongRounds(5, 4, onlyOneFits)
  assert.equal(wrong.length, 0, `${wrong.length} of ${ROUNDS} rounds were wrong, e.g. ${wrong[0]}`)
})

// ── Case 3 ─────────────────────────────────────────
test('case 3: second item unavailable rejects the bill and changes nothing', async () => {
  const soap = await addProduct('Soap', 10)
  const rice = await addProduct('Rice', 1)

  await assert.rejects(
    createBill(userId, bill([line(soap, 3), line(rice, 2)])),
    { name: 'BillError', status: 400, message: 'Insufficient stock for "Rice" (available: 1)' },
  )
  assert.deepEqual(
    { soap: await stockOf(soap), rice: await stockOf(rice), savedBills: await Sale.countDocuments() },
    { soap: 10, rice: 1, savedBills: 0 },
  )
})

// ── Case 4 ─────────────────────────────────────────
test('case 4: isPaid missing saves a paid bill with no udhaari entry', async () => {
  const soap = await addProduct('Soap', 10)
  await createBill(userId, bill([line(soap, 3)], {}))

  const sales = await Sale.find()
  assert.deepEqual(
    { paid: sales.map(s => s.isPaid), udhaariEntries: await Udhaari.countDocuments() },
    { paid: [true], udhaariEntries: 0 },
  )
})

// ── Case 5 ─────────────────────────────────────────
test('case 5: isPaid false saves an unpaid bill and exactly one udhaari entry', async () => {
  const soap = await addProduct('Soap', 10)
  await createBill(userId, bill([line(soap, 3)], { isPaid: false }))

  const sales = await Sale.find()
  const entries = await Udhaari.find()
  assert.deepEqual(sales.map(s => s.isPaid), [false])
  assert.equal(entries.length, 1)
  assert.equal(entries[0].customerName, 'Ramesh')
  assert.equal(entries[0].items, 'Soap x3')
  assert.equal(entries[0].totalAmount, 30)
  assert.equal(entries[0].paidAmount, 0)
  assert.equal(await stockOf(soap), 7)
})

// ── Case 6 ─────────────────────────────────────────
test('case 6: normal paid bill is saved and reduces stock', async () => {
  const soap = await addProduct('Soap', 10)
  const rice = await addProduct('Rice', 5)
  await createBill(userId, bill([line(soap, 3), line(rice, 2)]))

  const sales = await Sale.find()
  assert.equal(sales.length, 1)
  assert.equal(sales[0].isPaid, true)
  assert.equal(sales[0].totalAmount, 50)
  assert.deepEqual(sales[0].items.map(i => [i.productName, i.qty]), [['Soap', 3], ['Rice', 2]])
  assert.equal(await stockOf(soap), 7)
  assert.equal(await stockOf(rice), 3)
  assert.equal(await Udhaari.countDocuments(), 0)
})

// ── Rollback ───────────────────────────────────────
test('rollback: a failure after the first stock deduction leaves nothing changed', async (t) => {
  const soap = await addProduct('Soap', 10)
  const rice = await addProduct('Rice', 5)

  // Let the first deduction run, then fail the second one
  const realExec = mongoose.Query.prototype.exec
  const deductions = []
  t.mock.method(mongoose.Query.prototype, 'exec', async function (...args) {
    if (this.model !== Product || this.op !== 'updateOne') return realExec.apply(this, args)
    if (deductions.length === 1) throw new Error('simulated database failure')
    const result = await realExec.apply(this, args)
    deductions.push(result.modifiedCount)
    return result
  })

  await assert.rejects(
    createBill(userId, bill([line(soap, 3), line(rice, 2)], { isPaid: false })),
    { message: 'simulated database failure' },
  )
  assert.deepEqual(deductions, [1], 'the first deduction should have happened before the failure')
  assert.deepEqual(
    [await stockOf(soap), await stockOf(rice), await Sale.countDocuments(), await Udhaari.countDocuments()],
    [10, 5, 0, 0],
  )
})

test('rollback: a failure saving the udhaari entry undoes the stock and the bill', async (t) => {
  const soap = await addProduct('Soap', 10)
  t.mock.method(Udhaari, 'create', async () => { throw new Error('simulated udhaari failure') })

  await assert.rejects(
    createBill(userId, bill([line(soap, 3)], { isPaid: false })),
    { message: 'simulated udhaari failure' },
  )
  assert.deepEqual([await stockOf(soap), await Sale.countDocuments()], [10, 0])
})

test('same product on two lines is checked against its combined quantity', async () => {
  const soap = await addProduct('Soap', 10)
  await assert.rejects(
    createBill(userId, bill([line(soap, 6), line(soap, 6)])),
    { name: 'BillError', status: 400, message: 'Insufficient stock for "Soap" (available: 4)' },
  )
  assert.deepEqual([await stockOf(soap), await Sale.countDocuments()], [10, 0])
})
