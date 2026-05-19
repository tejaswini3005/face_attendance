import React, { useState } from 'react';
import Verify from './components/Verify';
import Logs from './components/Logs';
import Manage from './components/Manage'; 
import AutomatedRegister from './components/AutomatedRegister';  // new
import './App.css';

function App() {
  const [view, setView] = useState('register');

  return (
    <div className="App">
      <nav>
        <button onClick={() => setView('register')}>Register</button>
        <button onClick={() => setView('verify')}>Verify Attendance</button>
        <button onClick={() => setView('manage')}>Manage Users</button>   {/* new */}
        <button onClick={() => setView('logs')}>Attendance Logs</button>
      </nav>
      <main>
        {view === 'register' && <AutomatedRegister/>}
        {view === 'verify' && <Verify />}
        {view === 'manage' && <Manage />}   {/* new */}
        {view === 'logs' && <Logs />}
      </main>
    </div>
  );
}

export default App;