import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Layout } from './components/Layout'
import { getPage, normalizePath } from './content/pages'
import { HomePage } from './features/home/HomePage'
import { AboutPage, ContactPage, HowPage, PrivacyPage, TermsPage } from './features/pages/InfoPages'
import { CheckVoucherPage } from './features/pages/CheckVoucherPage'
import { PackagesPage } from './features/packages/PackagesPage'
import { OrderDialog } from './features/packages/OrderDialog'
import type { InternetPackage } from './features/packages/catalog'

export default function App({ path }: { path: string }) {
  const current = normalizePath(path)
  const [selected, setSelected] = useState<InternetPackage | null>(null)
  const routes = {
    '/': <HomePage onSelect={setSelected} />,
    '/paket': <PackagesPage onSelect={setSelected} />,
    '/cek-voucher': <CheckVoucherPage />,
    '/cara-pembelian': <HowPage />,
    '/tentang': <AboutPage />,
    '/kontak': <ContactPage />,
    '/syarat-ketentuan': <TermsPage />,
    '/kebijakan-privasi': <PrivacyPage />,
  }
  const page = current in routes ? routes[current as keyof typeof routes] : <section className="container not-found"><span className="eyebrow">404</span><h1>Sepertinya kita<br />belum terhubung.</h1><p>{getPage(current).description}</p><a className="button button-blue" href="/"><ArrowLeft size={18} aria-hidden="true" /> Kembali ke Beranda</a></section>
  return <Layout path={current}>{page}{selected && <OrderDialog item={selected} onClose={() => setSelected(null)} />}</Layout>
}
