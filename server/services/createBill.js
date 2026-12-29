import mongoose from 'mongoose'
import Sale from '../models/Sale.js'
import Product from '../models/Product.js'
import Udhaari from '../models/Udhaari.js'

// A bill the server refuses, with the HTTP status the route should send
export class BillError extends Error {
  constructor(status, message) {
    super(message)
    this.name = 'BillError'
    this.status = status
  }
}

const insufficientStock = (name, available) =>
  new BillError(400, `Insufficient stock for "${name}" (available: ${available})`)

// Save a multi-item bill for one shop and return the created sale.
// Stock, bill and udhaari entry are saved in one transaction, so either all of
// them are saved or none are. Transactions need MongoDB to run as a replica set.
export async function createBill(userId, body) {
  const { customerName, customerPhone, items, isPaid, date } = body

  if (!items || !Array.isArray(items) || items.length === 0) {
    throw new BillError(400, 'At least one item is required')
  }

  const today = date || new Date().toISOString().split('T')[0]
  const paid = isPaid !== false   // default true

  // MongoDB runs this again from the start if another bill changes the same
  // stock first, so everything it builds up has to be created inside it.
  return mongoose.connection.transaction(async (session) => {
    const { resolvedItems, totalAmount } = await validateItems(userId, items, session)

    for (const { productId, productName, qty } of resolvedItems) {
      const { modifiedCount } = await Product.updateOne(
        { _id: productId, userId, stock: { $gte: qty } },
        { $inc: { stock: -qty } },
        { session },
      )
      if (modifiedCount !== 1) {
        const current = await Product.findOne({ _id: productId, userId }).session(session)
        throw insufficientStock(productName, current?.stock ?? 0)
      }
    }

    const [sale] = await Sale.create([{
      items: resolvedItems,
      customerName: customerName || '',
      customerPhone: customerPhone || '',
      totalAmount,
      isPaid: paid,
      date: today,
      userId,
    }], { session })

    // If unpaid → auto-create Udhaari entry
    if (!paid) {
      const itemsSummary = resolvedItems.map(i => `${i.productName} x${i.qty}`).join(', ')
      await Udhaari.create([{
        customerName: customerName || 'Unknown Customer',
        phone: customerPhone || '',
        items: itemsSummary,
        totalAmount,
        paidAmount: 0,
        userId,
      }], { session })
    }

    return sale
  })
}

// Check every item before any stock changes
async function validateItems(userId, items, session) {
  const resolvedItems = []
  const remaining = new Map()   // stock left per product, as one can be on several lines
  let totalAmount = 0

  for (const item of items) {
    const { productId, qty, sellingPrice } = item
    if (!productId || !qty || !sellingPrice) {
      throw new BillError(400, 'Each item needs productId, qty and sellingPrice')
    }
    if (!(Number(qty) >= 1) || !(Number(sellingPrice) >= 0)) {
      throw new BillError(400, 'Quantity must be at least 1 and price cannot be negative')
    }

    const product = await Product.findOne({ _id: productId, userId }).session(session)
    if (!product) throw new BillError(404, `Product not found: ${productId}`)

    const key = String(product._id)
    const available = remaining.has(key) ? remaining.get(key) : product.stock
    if (available < Number(qty)) throw insufficientStock(product.name, available)
    remaining.set(key, available - Number(qty))

    resolvedItems.push({
      productId,
      productName: product.name,
      qty: Number(qty),
      sellingPrice: Number(sellingPrice),
    })
    totalAmount += Number(qty) * Number(sellingPrice)
  }

  return { resolvedItems, totalAmount }
}
