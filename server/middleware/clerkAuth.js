import { getAuth } from '@clerk/express'

/**
 * clerkMiddleware() (see index.js) has already verified the session token.
 * This rejects signed-out requests and sets req.userId, which all our routes use.
 */
export default function clerkAuth(req, res, next) {
  if (req.method === 'OPTIONS') {
    return next()
  }

  const { userId } = getAuth(req)
  if (!userId) {
    return res.status(401).json({ message: 'Unauthorized' })
  }

  req.userId = userId
  next()
}
