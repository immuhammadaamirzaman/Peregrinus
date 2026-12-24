import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { toast } from 'sonner'

import { useAuth } from '@/auth/AuthContext'
import { getApiErrorMessage } from '@/lib/api'
import { confirmPassword, NEW_PASSWORD_HINT, newPassword } from '@/lib/password'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Input } from '@/components/ui/Input'

const schema = z
  .object({
    current: z.string().min(1, 'Enter your current password'),
    password: newPassword,
    confirm: confirmPassword,
  })
  .refine((d) => d.password === d.confirm, {
    message: 'Passwords do not match',
    path: ['confirm'],
  })
type FormValues = z.infer<typeof schema>

export function ChangePasswordForm() {
  const { user, changePassword } = useAuth()
  const [formError, setFormError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null)
    try {
      await changePassword(values.current, values.password)
      reset()
      toast.success('Password changed. Your other sessions were signed out.')
    } catch (err) {
      setFormError(getApiErrorMessage(err, 'Could not change your password.'))
    }
  })

  return (
    <form onSubmit={onSubmit} className="max-w-md space-y-4" noValidate>
      {formError && <Alert tone="error">{formError}</Alert>}

      {/* Tells password managers which account to update. */}
      <input type="text" autoComplete="username" value={user?.email ?? ''} readOnly hidden />

      <Field
        label="Current password"
        htmlFor="current"
        error={errors.current?.message}
        required
      >
        <Input
          id="current"
          type="password"
          autoComplete="current-password"
          invalid={!!errors.current}
          {...register('current')}
        />
      </Field>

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
          invalid={!!errors.confirm}
          {...register('confirm')}
        />
      </Field>

      <Button type="submit" loading={isSubmitting}>
        Change password
      </Button>
    </form>
  )
}
