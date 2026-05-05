from flask import Flask, render_template_string, request, redirect, send_from_directory
import stripe
import os

app = Flask(__name__)
stripe.api_key = os.environ.get("STRIPE_API_KEY", "")

if not stripe.api_key:
    raise RuntimeError("Missing STRIPE_API_KEY environment variable")

LICENSES = {
    "basic": {"name": "Basic License", "price": 999, "features": ["Core features", "Email support", "1 user"]},
    "pro": {"name": "Pro License", "price": 1999, "features": ["All Basic features", "Priority support", "5 users", "Advanced analytics"]},
    "enterprise": {"name": "Enterprise License", "price": 4999, "features": ["All Pro features", "24/7 support", "Unlimited users", "Custom integrations"]}
}

@app.route('/')
def index():
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <title>ClipFactory Pro - License Purchase</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            background: #0d0d1a;
            color: #e0e0e0;
            font-family: "Segoe UI", sans-serif;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            padding: 40px 20px;
            position: relative;
        }
        
        .logo-corner {
            position: fixed;
            top: 20px;
            right: 20px;
            width: 80px;
            height: 80px;
            z-index: 100;
            opacity: 0.9;
            transition: opacity 0.2s;
        }
        
        .logo-corner:hover {
            opacity: 1;
        }
        
        .logo-corner img {
            width: 100%;
            height: 100%;
            object-fit: contain;
        }
        
        .header {
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 8px;
        }
        
        .bolt { color: #f5c400; font-size: 2.5rem; }
        
        .brand {
            font-size: 2.8rem;
            font-weight: 800;
            color: #ffffff;
            letter-spacing: 1px;
        }
        
        .brand-sub {
            font-size: 1rem;
            color: #7a7a9a;
            margin-bottom: 6px;
            text-align: center;
        }
        
        .brand-desc {
            font-size: 0.85rem;
            color: #4a4a6a;
            margin-bottom: 50px;
            text-align: center;
        }
        
        .cards {
            display: flex;
            gap: 24px;
            flex-wrap: wrap;
            justify-content: center;
            margin-bottom: 80px;
        }
        
        .card {
            background: #13132a;
            border: 1px solid #2a2a4a;
            border-radius: 16px;
            padding: 36px 28px;
            width: 280px;
            transition: transform 0.2s, border-color 0.2s, box-shadow 0.2s;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        
        .card:hover {
            transform: translateY(-8px);
            border-color: #f5c400;
            box-shadow: 0 8px 30px rgba(245, 196, 0, 0.15);
        }
        
        .card-title {
            font-size: 1.5rem;
            font-weight: 800;
            color: #ffffff;
        }
        
        .card-price {
            font-size: 2.2rem;
            font-weight: 800;
            color: #f5c400;
        }
        
        .card-period {
            font-size: 0.75rem;
            color: #7a7a9a;
        }
        
        .card-features {
            display: flex;
            flex-direction: column;
            gap: 12px;
            flex: 1;
        }
        
        .feature {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 0.9rem;
        }
        
        .checkmark {
            color: #00e676;
            font-weight: 800;
            font-size: 1.1rem;
        }
        
        .btn {
            background: #f5c400;
            color: #000000;
            border: none;
            padding: 12px 24px;
            border-radius: 8px;
            font-weight: 800;
            font-size: 0.95rem;
            cursor: pointer;
            transition: all 0.2s;
            margin-top: auto;
        }
        
        .btn:hover {
            background: #e6b300;
            transform: scale(1.02);
        }
        
        .videos-section {
            background: #13132a;
            border: 1px solid #2a2a4a;
            border-radius: 16px;
            padding: 40px;
            width: 100%;
            max-width: 1000px;
            margin-top: 60px;
        }
        
        .section-title {
            font-size: 1.8rem;
            font-weight: 800;
            color: #ffffff;
            text-align: center;
            margin-bottom: 40px;
        }
        
        .videos-grid {
            display: flex;
            flex-wrap: wrap;
            gap: 20px;
            justify-content: center;
        }
        
        .video-thumb {
            position: relative;
            overflow: hidden;
            border-radius: 12px;
            border: 1px solid #2a2a4a;
            transition: all 0.2s;
            cursor: pointer;
        }
        
        .video-thumb:hover {
            border-color: #f5c400;
            box-shadow: 0 8px 20px rgba(245, 196, 0, 0.2);
        }
        
        .thumb-original {
            width: 200px;
            height: 120px;
        }
        
        .thumb-small {
            width: 140px;
            height: 85px;
        }
        
        .video-thumb img {
            width: 100%;
            height: 100%;
            object-fit: cover;
        }
        
        .thumb-label {
            position: absolute;
            bottom: 8px;
            left: 8px;
            background: rgba(0, 0, 0, 0.7);
            color: #00e676;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 800;
        }
        
        .arrow {
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 2rem;
            color: #f5c400;
            margin: 0 30px;
        }
        
        .top-row {
            display: flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 40px;
            flex-wrap: wrap;
            gap: 20px;
        }
        
        .clips-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
            gap: 16px;
            margin-top: 20px;
        }
        
        .error-msg {
            color: #ff6b6b;
            margin-bottom: 20px;
            font-size: 0.9rem;
        }
    </style>
</head>
<body>
    <div class="logo-corner">
        <img src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 400'%3E%3Cdefs%3E%3Cstyle%3E.cls-1%7Bfill:%23ffd700%7D.cls-2%7Bfill:%230051ff%7D%3C/style%3E%3C/defs%3E%3Cpath class='cls-1' d='M240 80c0-30 25-55 55-55s55 25 55 55v110c0 30-25 55-55 55h-55V80z'/%3E%3Cpath class='cls-2' d='M160 200c0-30 25-55 55-55h55v110c0 30-25 55-55 55s-55-25-55-55v-55z'/%3E%3Cpath class='cls-1' d='M160 200v55c0 30-25 55-55 55s-55-25-55-55c0-30 25-55 55-55h55z'/%3E%3C/svg%3E" alt="ClipFactory Pro Logo">
    </div>
    
    <div class="header">
        <span class="bolt">⚡</span>
        <div class="brand">ClipFactory Pro</div>
    </div>
    <div class="brand-sub">Professional Video Clipping Software</div>
    <div class="brand-desc">Choose your plan and unlock powerful features</div>
    
    {% if error %}
    <div class="error-msg">Error: {{ error }}</div>
    {% endif %}
    
    <div class="cards">
        <div class="card">
            <div class="card-title">Basic</div>
            <div class="card-price">$9.99<span class="card-period">/month</span></div>
            <div class="card-features">
                <div class="feature"><span class="checkmark">✓</span> Core features</div>
                <div class="feature"><span class="checkmark">✓</span> Email support</div>
                <div class="feature"><span class="checkmark">✓</span> 1 user</div>
            </div>
            <form method="POST" action="/checkout">
                <input type="hidden" name="license" value="basic">
                <button class="btn">Choose Plan</button>
            </form>
        </div>
        
        <div class="card">
            <div class="card-title">Pro</div>
            <div class="card-price">$19.99<span class="card-period">/month</span></div>
            <div class="card-features">
                <div class="feature"><span class="checkmark">✓</span> All Basic features</div>
                <div class="feature"><span class="checkmark">✓</span> Priority support</div>
                <div class="feature"><span class="checkmark">✓</span> 5 users</div>
                <div class="feature"><span class="checkmark">✓</span> Advanced analytics</div>
            </div>
            <form method="POST" action="/checkout">
                <input type="hidden" name="license" value="pro">
                <button class="btn">Choose Plan</button>
            </form>
        </div>
        
        <div class="card">
            <div class="card-title">Enterprise</div>
            <div class="card-price">$49.99<span class="card-period">/month</span></div>
            <div class="card-features">
                <div class="feature"><span class="checkmark">✓</span> All Pro features</div>
                <div class="feature"><span class="checkmark">✓</span> 24/7 support</div>
                <div class="feature"><span class="checkmark">✓</span> Unlimited users</div>
                <div class="feature"><span class="checkmark">✓</span> Custom integrations</div>
            </div>
            <form method="POST" action="/checkout">
                <input type="hidden" name="license" value="enterprise">
                <button class="btn">Choose Plan</button>
            </form>
        </div>
    </div>
    
    <div class="videos-section">
        <div class="section-title">Sample Videos</div>
                
        <div class="top-row">
            <div class="video-thumb thumb-original">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Original Video">
                <div class="thumb-label">Original</div>
                <div class="thumb-label" style="color:#f5c400; font-weight:800; bottom:auto; top:8px;">26:43</div>
            </div>
            <div class="arrow">→</div>
        </div>
        
        <div class="clips-grid">
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 1">
                <div class="thumb-label">Clip #1</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
            
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 2">
                <div class="thumb-label">Clip #2</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
            
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 3">
                <div class="thumb-label">Clip #3</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
            
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 4">
                <div class="thumb-label">Clip #4</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
            
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 5">
                <div class="thumb-label">Clip #5</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
            
            <div class="video-thumb thumb-small">
                <img src="https://i.imgur.com/9Q8X9qL.jpg" alt="Clip 6">
                <div class="thumb-label">Clip #6</div>
                <div class="thumb-label" style="color:#00e676; font-weight:800;">0:30</div>
            </div>
        </div>
    </div>

</body>
</html>
    ''', error=request.args.get('error'))

@app.route('/checkout', methods=['POST'])
def checkout():
    license_type = request.form.get('license')
    license = LICENSES.get(license_type)
    if not license:
        return redirect('/?error=Invalid license type')
    try:
        session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price_data': {
                    'currency': 'usd',
                    'product_data': {'name': license['name']},
                    'unit_amount': license['price'],
                },
                'quantity': 1,
            }],
            mode='payment',
            success_url='http://127.0.0.1:5001/success',
            cancel_url='http://127.0.0.1:5001/',
        )
        return redirect(session.url)
    except Exception as e:
        return redirect(f'/?error={str(e)}')

@app.route('/success')
def success():
    return '''
    <div style="background:#0d0d1a; height:100vh; display:flex; flex-direction:column;
    align-items:center; justify-content:center; font-family:Segoe UI;">
        <div style="display:flex; align-items:center; gap:10px; margin-bottom:20px;">
            <span style="color:#f5c400; font-size:2.5rem;">⚡</span>
            <span style="color:#ffffff; font-size:2.5rem; font-weight:800;">ClipFactory Pro</span>
        </div>
        <div style="color:#f5c400; font-size:1.5rem; font-weight:800;">✅ Payment Successful!</div>
        <div style="color:#7a7a9a; margin-top:10px;">Thank you for your purchase!</div>
        <div style="margin-top:30px;">
            <a href="/download" style="background:#f5c400; color:#000; padding:12px 24px; text-decoration:none; border-radius:8px; font-weight:800;">📥 Download ClipFactory Pro</a>
        </div>
    </div>
    '''

@app.route('/download')
def download():
    return send_from_directory(directory=os.path.join(os.path.dirname(__file__), 'dist'), path='Clipper.exe', as_attachment=True)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5001)))