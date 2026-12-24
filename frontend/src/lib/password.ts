import { z } from 'zod'

export const NEW_PASSWORD_HINT = 'At least 12 characters.'

/** Rules for a password being set. The backend enforces the same limits. */
export const newPassword = z
  .string()
  .min(12, 'Password must be at least 12 characters')
  .max(128, 'Password must be at most 128 characters')

export const confirmPassword = z.string().min(1, 'Please confirm your password')
