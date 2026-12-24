import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import CloudGate from './CloudGate'
import {CLOUD} from './cloudMode'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {CLOUD ? <CloudGate/> : <App/>}
  </React.StrictMode>,
)
