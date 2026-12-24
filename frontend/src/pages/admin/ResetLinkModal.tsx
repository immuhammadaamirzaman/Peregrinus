import { Copy } from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { formatDateTime } from '@/lib/format'
import type { PasswordResetLink } from '@/types/api'

/** Shows an admin the one-time link to pass on to a user. */
export function ResetLinkModal({
  email,
  link,
  onClose,
}: {
  email: string
  link: PasswordResetLink
  onClose: () => void
}) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(link.url)
      toast.success('Link copied.')
    } catch {
      // The clipboard is only available on HTTPS and localhost.
      toast.error('Could not copy. Select the link and copy it by hand.')
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Password reset link"
      description={`For ${email}`}
      footer={<Button onClick={onClose}>Done</Button>}
    >
      <div className="flex gap-2">
        <Input
          readOnly
          value={link.url}
          aria-label="Password reset link"
          onFocus={(e) => e.target.select()}
        />
        <Button variant="secondary" onClick={copy}>
          <Copy className="h-4 w-4" />
          Copy
        </Button>
      </div>
      <p className="mt-3 text-sm text-muted">
        Send this privately: anyone who opens it can choose the password. It works
        once and expires {formatDateTime(link.expires_at)}. Their current password
        keeps working until the link is used.
      </p>
    </Modal>
  )
}
