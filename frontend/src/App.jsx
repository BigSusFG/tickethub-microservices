import React, { useEffect, useMemo, useState } from 'react'

async function api(path, options={}) {
  const r = await fetch(path, {headers:{'Content-Type':'application/json', ...(options.headers||{})}, ...options})
  let data = null
  try { data = await r.json() } catch { data = {detail:'Invalid response'} }
  if (!r.ok) throw Object.assign(new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail)), {status:r.status, data})
  return data
}

const money = n => new Intl.NumberFormat('es-MX',{style:'currency',currency:'MXN'}).format(n)
const serviceUp = (status, name) => status?.services?.[name]?.status === 'UP'


function TopologyMap({topology}){
  if(!topology?.nodes?.length) return <div className="topology-loading">Cargando topologia...</div>
  const nodes = Object.fromEntries(topology.nodes.map(n=>[n.id,n]))
  const nodeWidth = 126
  const nodeHeight = 54
  const nodeClass = n => `topology-node ${n.kind||'service'} ${String(n.status||'UNKNOWN').toLowerCase()}`
  return <div className="topology-wrap">
    <svg className="topology" viewBox="0 0 1000 630" role="img" aria-label="Mapa en vivo de microservicios">
      <defs>
        <marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth">
          <path d="M0,0 L0,6 L7,3 z" className="topology-arrow" />
        </marker>
      </defs>
      <g className="topology-edges">
        {topology.edges.map((e,i)=>{
          const a=nodes[e.from], b=nodes[e.to]
          if(!a||!b) return null
          return <g key={`${e.from}-${e.to}-${i}`}>
            <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} markerEnd="url(#arrow)" />
            {e.label && <text x={(a.x+b.x)/2} y={(a.y+b.y)/2-6}>{e.label}</text>}
          </g>
        })}
      </g>
      <g>
        {topology.nodes.map(n=><g key={n.id} className={nodeClass(n)} transform={`translate(${n.x-nodeWidth/2},${n.y-nodeHeight/2})`}>
          <rect width={nodeWidth} height={nodeHeight} rx="13" />
          <circle cx="15" cy="15" r="5" />
          <text className="node-label" x={nodeWidth/2} y="28" textAnchor="middle">{n.label}</text>
          <text className="node-status" x={nodeWidth/2} y="44" textAnchor="middle">{n.status}</text>
        </g>)}
      </g>
    </svg>
    <div className="topology-legend"><span><i className="legend-dot up"></i>UP</span><span><i className="legend-dot down"></i>DOWN</span><span><i className="legend-dot unknown"></i>UNKNOWN</span></div>
  </div>
}

export default function App(){
  const [view,setView]=useState('home')
  const [concerts,setConcerts]=useState([])
  const [concert,setConcert]=useState(null)
  const [seats,setSeats]=useState([])
  const [selected,setSelected]=useState([])
  const [reservation,setReservation]=useState(null)
  const [result,setResult]=useState(null)
  const [tickets,setTickets]=useState([])
  const [status,setStatus]=useState(null)
  const [topology,setTopology]=useState(null)
  const [recommendations,setRecommendations]=useState([])
  const [error,setError]=useState('')
  const [profile,setProfile]=useState(()=>JSON.parse(localStorage.getItem('tickethub_profile')||'{"name":"Isaac","email":"isaac@example.com"}'))
  const [failPayment,setFailPayment]=useState(false)
  const [reserving,setReserving]=useState(false)
  const [reserveError,setReserveError]=useState('')

  useEffect(()=>{ loadConcerts(); loadStatus(); const t=setInterval(loadStatus,3000); return()=>clearInterval(t)},[])
  useEffect(()=>localStorage.setItem('tickethub_profile',JSON.stringify(profile)),[profile])

  async function loadConcerts(){ try{setConcerts(await api('/api/concerts'));setError('')}catch(e){setError(e.message)} }
  async function loadStatus(){ try{const [st,tp]=await Promise.all([api('/api/system/status'),api('/api/system/topology')]);setStatus(st);setTopology(tp)}catch{setStatus(null);setTopology(null)} }
  async function openConcert(c){ setConcert(c);setView('detail');setRecommendations([]); try{ if(serviceUp(status,'recommendations')) setRecommendations(await api(`/api/recommendations?concert_id=${c.id}`)) }catch{} }
  async function openSeats(){ try{setSeats(await api(`/api/concerts/${concert.id}/seats`));setSelected([]);setView('seats')}catch(e){setError(e.message)} }
  function toggleSeat(code,statusValue){ if(statusValue!=='AVAILABLE') return; setSelected(s=>s.includes(code)?s.filter(x=>x!==code):s.length<6?[...s,code]:s) }
  async function reserve(){
    if(!selected.length) return
    setReserving(true); setReserveError(''); setError('')
    try{
      const r=await api('/api/reservations',{method:'POST',body:JSON.stringify({user_email:profile.email,concert_id:concert.id,seat_codes:selected})})
      setReservation(r); setView('checkout')
    }catch(e){
      setReserveError(e.message); setError(e.message)
      try{setSeats(await api(`/api/concerts/${concert.id}/seats`))}catch{}
    }finally{setReserving(false)}
  }
  async function checkout(){ try{setError(''); const r=await api('/api/checkout',{method:'POST',body:JSON.stringify({reservation_id:reservation.id,payment_method:'CARD',simulate_payment_failure:failPayment})});setResult(r);setView('success')}catch(e){setError(e.message)} }
  async function loadTickets(){ try{setTickets(await api(`/api/tickets?user_email=${encodeURIComponent(profile.email)}`));setView('tickets')}catch(e){setError(e.message)} }
  async function cancelOrder(orderId){ try{await api(`/api/cancellations/${orderId}`,{method:'POST'});await loadTickets()}catch(e){setError(e.message)} }
  async function saveProfile(){ try{await api('/api/users',{method:'POST',body:JSON.stringify(profile)});setError('Perfil guardado')}catch(e){setError(e.message)} }

  const total = useMemo(()=>seats.filter(s=>selected.includes(s.seat_code)).reduce((a,b)=>a+b.price,0),[seats,selected])
  const paymentAvailable = serviceUp(status,'payments') && serviceUp(status,'saga') && serviceUp(status,'orders') && serviceUp(status,'tickets')

  return <div className="app">
    <header className="nav">
      <div className="brand" onClick={()=>setView('home')}>TicketHub</div>
      <nav>
        <button onClick={()=>setView('home')}>Conciertos</button>
        {serviceUp(status,'tickets') && <button onClick={loadTickets}>Mis boletos</button>}
        <button onClick={()=>setView('status')}>Arquitectura</button>
      </nav>
    </header>
    {error && <div className="banner">{error}<button onClick={()=>setError('')}>x</button></div>}
    <main>
      {view==='home' && <>
        <section className="hero"><div><p className="kicker">MICROSERVICIOS + PWA</p><h1>Tu proximo concierto empieza aqui</h1><p>Reserva asientos, compra y administra boletos en una arquitectura distribuida.</p></div></section>
        <section className="profile card"><h2>Perfil de prueba</h2><div className="formrow"><input value={profile.name} onChange={e=>setProfile({...profile,name:e.target.value})} placeholder="Nombre"/><input value={profile.email} onChange={e=>setProfile({...profile,email:e.target.value})} placeholder="Correo"/><button onClick={saveProfile}>Guardar</button></div></section>
        <section><div className="section-title"><h2>Conciertos</h2><span>{concerts.length} eventos</span></div><div className="grid">{concerts.map(c=><article className="concert-card" key={c.id} onClick={()=>openConcert(c)}><img src={c.image_url}/><div><span className="tag">{c.genre}</span><h3>{c.title}</h3><p>{c.artist}</p><p>{c.venue}</p><strong>Desde {money(c.min_price)}</strong></div></article>)}</div></section>
      </>}

      {view==='detail' && concert && <>
        <button className="back" onClick={()=>setView('home')}>Volver</button>
        <section className="detail card"><img src={concert.image_url}/><div><span className="tag">{concert.genre}</span><h1>{concert.title}</h1><h3>{concert.artist}</h3><p>{concert.description}</p><p>{concert.venue} · {new Date(concert.event_date).toLocaleString('es-MX')}</p><button onClick={openSeats} disabled={!serviceUp(status,'seats')||!serviceUp(status,'reservations')}>Seleccionar asientos</button></div></section>
        {serviceUp(status,'recommendations') && recommendations.length>0 && <section><div className="section-title"><h2>Tambien podria interesarte</h2></div><div className="grid small">{recommendations.map(c=><article className="concert-card" key={c.id} onClick={()=>openConcert(c)}><img src={c.image_url}/><div><h3>{c.title}</h3><p>{c.artist}</p></div></article>)}</div></section>}
      </>}

      {view==='seats' && <><button className="back" onClick={()=>setView('detail')}>Volver</button><section className="card"><h2>Selecciona tus asientos</h2><div className="stage">ESCENARIO</div><div className="seatmap">{seats.map(s=><button key={s.seat_code} className={`seat ${s.status.toLowerCase()} ${selected.includes(s.seat_code)?'selected':''}`} onClick={()=>toggleSeat(s.seat_code,s.status)}>{s.seat_code}<small>{money(s.price)}</small></button>)}</div><div className="legend"><span>Disponible</span><span>Reservado</span><span>Vendido</span></div><div className="checkoutbar"><div><b>{selected.length} asientos</b><div>{money(total)}</div>{reserveError&&<small className="inline-error">{reserveError}</small>}</div><button disabled={!selected.length||reserving} onClick={reserve}>{reserving?'Reservando...':'Reservar 2 min'}</button></div></section></>}

      {view==='checkout' && reservation && <><button className="back" onClick={()=>setView('seats')}>Volver</button><section className="card checkout"><h2>Finalizar compra</h2><p>Reserva: {reservation.id}</p><p>Asientos: {reservation.seat_codes.join(', ')}</p><h3>Total: {money(reservation.total)}</h3>{paymentAvailable?<><label className="check"><input type="checkbox" checked={failPayment} onChange={e=>setFailPayment(e.target.checked)}/> Simular fallo de pago para probar Saga</label><button onClick={checkout}>Confirmar compra</button></>:<div className="degraded">Pagos temporalmente no disponibles. Puedes seguir navegando, pero el checkout esta deshabilitado.</div>}</section></>}

      {view==='success' && result && <section className="card success"><div className="ok">OK</div><h1>Compra confirmada</h1><p>Orden {result.order.id}</p><p>{result.tickets.length} boleto(s) generado(s)</p><button onClick={loadTickets}>Ver mis boletos</button><details><summary>Ver pasos de la Saga</summary><pre>{JSON.stringify(result.steps,null,2)}</pre></details></section>}

      {view==='tickets' && <section><div className="section-title"><h2>Mis boletos</h2><span>{profile.email}</span></div><div className="ticketgrid">{tickets.map(t=><article className={`ticket card ${t.status==='REVOKED'?'revoked':''}`} key={t.id}><h3>{t.concert_title}</h3><p>{t.venue}</p><p>Asiento <b>{t.seat_code}</b></p><div className="qr">{t.qr_token.slice(0,8).toUpperCase()}</div><span className="tag">{t.status}</span>{t.status==='VALID'&&<button className="danger" onClick={()=>cancelOrder(t.order_id)}>Cancelar compra</button>}</article>)}</div></section>}

      {view==='status' && <section><div className="section-title"><div><h2>Arquitectura en vivo</h2><p className="muted">El monitor consulta cada microservicio y el mapa se actualiza automaticamente cada 3 segundos.</p></div><span>LIVE · 3 s</span></div><section className="card architecture-card"><TopologyMap topology={topology}/></section><div className="section-title"><h2>Estado de servicios</h2><span>{Object.values(status?.services||{}).filter(v=>v.status==='UP').length}/{Object.keys(status?.services||{}).length} UP</span></div><div className="statusgrid">{Object.entries(status?.services||{}).map(([name,v])=><article className="status-card card" key={name}><span className={`dot ${v.status==='UP'?'up':'down'}`}></span><div><b>{name}</b><p>{v.status}{v.code?` · HTTP ${v.code}`:''}</p></div></article>)}</div><section className="card infra-card"><div><h3>Infraestructura</h3><pre>{JSON.stringify(status?.infrastructure||{},null,2)}</pre></div><div><h3>Circuit breaker</h3><pre>{JSON.stringify(status?.gateway||{},null,2)}</pre></div></section></section>}
    </main>
  </div>
}
