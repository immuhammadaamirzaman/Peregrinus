import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { MailCheck } from 'lucide-react'

import { authApi } from '@/api/auth'
import { getApiErrorMessage } from '@/lib/api'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Input } from '@/components/ui/Input'
import { AuthShell } from '@/pages/auth/AuthShell'

const schema = z.object({
  email: z.string().min(1, 'Email is required').email('Enter a valid email'),
})
type FormValues = z.infer<typeof schema>

export function ForgotPasswordPage() {
  const [formError, setFormError] = useState<string | null>(null)
  const [sentTo, setSentTo] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  const onSubmit = handleSubmit(async ({ email }) => {
    setFormError(null)
    try {
      await authApi.forgotPassword(email)
      setSentTo(email)
    } catch (err) {
      setFormError(getApiErrorMessage(err, 'Could not send the reset link.'))
    }
  })

  if (sentTo) {
    return (
      <AuthShell title="Check your email">
        <div className="flex flex-col items-center text-center">
          <MailCheck className="animate-pop mb-3 h-12 w-12 text-success" />
          <p className="text-sm text-muted">
            If <strong className="break-all text-ink">{sentTo}</strong> has an active
            account, a reset link is on its way. It works once and expires soon.
          </p>
          <p className="mt-3 text-sm text-muted">
            Nothing after a few minutes? Check your spam folder, or ask an
            administrator for a reset link.
          </p>
          <Link to="/login" className="mt-6 w-full">
            <Button className="w-full">Back to sign in</Button>
          </Link>
        </div>
      </AuthShell>
    )
  }

  return (
    <AuthShell
      title="Forgot your password?"
      subtitle="Enter your email and we'll send you a link to reset it"
      footer={
        <Link
          to="/login"
          className="font-medium text-brand-600 transition-colors duration-(--motion-fast) hover:text-brand-700"
        >
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {formError && <Alert tone="error">{formError}</Alert>}

        <Field label="Email" htmlFor="email" error={errors.email?.message} required>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            placeholder="you@company.com"
            invalid={!!errors.email}
            {...register('email')}
          />
        </Field>

        <Button type="submit" className="w-full" loading={isSubmitting}>
          Send reset link
        </Button>
      </form>
    </AuthShell>
  )
}
