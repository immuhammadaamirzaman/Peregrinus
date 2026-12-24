import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { CheckCircle2 } from 'lucide-react'

import { authApi } from '@/api/auth'
import { useAuth } from '@/auth/AuthContext'
import { getApiErrorMessage } from '@/lib/api'
import { confirmPassword, NEW_PASSWORD_HINT, newPassword } from '@/lib/password'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Input } from '@/components/ui/Input'
import { AuthShell } from '@/pages/auth/AuthShell'

const schema = z
  .object({ password: newPassword, confirm: confirmPassword })
  .refine((d) => d.password === d.confirm, {
    message: 'Passwords do not match',
    path: ['confirm'],
  })
type FormValues = z.infer<typeof schema>

export function ResetPasswordPage() {
  const { isAuthenticated, logout } = useAuth()
  // The token follows the "#", so browsers never send it to the web server.
  const { hash } = useLocation()
  const token = new URLSearchParams(hash.slice(1)).get('token')
  const [formError, setFormError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  const onSubmit = handleSubmit(async ({ password }) => {
    if (!token) return
    setFormError(null)
    try {
      await authApi.resetPassword(token, password)
      // Whoever is signed in here, let them sign in with the new password.
      if (isAuthenticated) logout()
      setDone(true)
    } catch (err) {
      setFormError(getApiErrorMessage(err, 'Could not reset your password.'))
    }
  })

  if (done) {
    return (
      <AuthShell title="Password changed">
        <div className="flex flex-col items-center text-center">
          <CheckCircle2 className="animate-pop mb-3 h-12 w-12 text-success" />
          <p className="text-sm text-muted">
            You&apos;ve been signed out everywhere. Sign in with your new password to
            continue.
          </p>
          <Link to="/login" className="mt-6 w-full">
            <Button className="w-full">Sign in</Button>
          </Link>
        </div>
      </AuthShell>
    )
  }

  return (
    <AuthShell
      title="Choose a new password"
      footer={
        <Link
          to="/forgot-password"
          className="font-medium text-brand-600 transition-colors duration-(--motion-fast) hover:text-brand-700"
        >
          Request a new link
        </Link>
      }
    >
      {token ? (
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {formError && <Alert tone="error">{formError}</Alert>}

          <Field
            label="New password"
            htmlFor="password"
            error={errors.password?.message}
            hint={NEW_PASSWORD_HINT}
            required
          >
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              placeholder="••••••••"
              invalid={!!errors.password}
              {...register('password')}
            />
          </Field>

          <Field
            label="Confirm new password"
            htmlFor="confirm"
            error={errors.confirm?.message}
            required
          >
            <Input
              id="confirm"
              type="password"
              autoComplete="new-password"
              placeholder="••••••••"
              invalid={!!errors.confirm}
              {...register('confirm')}
            />
          </Field>

          <Button type="submit" className="w-full" loading={isSubmitting}>
            Change password
          </Button>
        </form>
      ) : (
        <Alert tone="error">
          This reset link is incomplete. Copy the whole link, or request a new one.
        </Alert>
      )}
    </AuthShell>
  )
}
