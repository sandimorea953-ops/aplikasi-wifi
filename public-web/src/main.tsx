import { createRoot, hydrateRoot } from 'react-dom/client'
import '@fontsource/plus-jakarta-sans/latin-500.css'
import '@fontsource/plus-jakarta-sans/latin-600.css'
import '@fontsource/plus-jakarta-sans/latin-700.css'
import '@fontsource/plus-jakarta-sans/latin-800.css'
import '@fontsource/dm-sans/latin-400.css'
import '@fontsource/dm-sans/latin-500.css'
import '@fontsource/dm-sans/latin-600.css'
import './styles.css'
import App from './App'
import { getPage } from './content/pages'

const element = document.getElementById('root')!
const path = window.location.pathname
document.title = `${getPage(path).title} | BiConnect`
if (element.querySelector('main')) hydrateRoot(element, <App path={path} />)
else createRoot(element).render(<App path={path} />)
