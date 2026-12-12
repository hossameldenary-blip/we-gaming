import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { registerAppUpdates } from './appUpdate'
import './styles.css'

registerAppUpdates()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
