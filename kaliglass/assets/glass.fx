// KALI GLASS: Roblox's white pages as liquid glass. Own work, MIT like the rest of the app.
// A game is never touched: without a page of pure white, every pixel goes out as it came in. Nothing is bent, so text stays sharp.
// POWER, 0 to 1, is written above this text.
uniform float Time < source = "timer"; >;
texture Back : COLOR;
sampler Game { Texture = Back; AddressU = CLAMP; AddressV = CLAMP; };
texture Found { Width = 1; Height = 1; Format = RGBA8; };
sampler Page { Texture = Found; MinFilter = POINT; MagFilter = POINT; MipFilter = POINT; };

void Whole(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 uv : TEXCOORD)
{
    uv.x = (id == 2) ? 2.0 : 0.0;
    uv.y = (id == 1) ? 2.0 : 0.0;
    pos = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

float White(float2 uv)
{
    float3 c = tex2Dlod(Game, float4(uv, 0.0, 0.0)).rgb;
    return step(0.995, min(c.r, min(c.g, c.b)));
}

// Roblox's pages are white down the whole left side and for a good part of the rest. One pixel holds the answer.
float4 Look(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    float all_ = 0.0, side = 0.0;
    for (int y = 0; y < 14; y++)
    {
        float v = (y + 0.5) / 14.0;
        side += White(float2(0.004, v)) + White(float2(0.052, v));
        for (int x = 0; x < 16; x++)
            all_ += White(float2((x + 0.37) / 16.0, v));
    }
    return (all_ > 224.0 * 0.22 && side > 28.0 * 0.6) ? 1.0 : 0.0;
}

float Spot(float2 p, float2 at, float size)
{
    float2 d = p - at;
    return exp(-dot(d, d) / (size * size));
}

// light falling through coloured glass
float3 Behind(float2 uv)
{
    float t = Time * 0.00032;
    float2 p = float2(uv.x * BUFFER_WIDTH / BUFFER_HEIGHT, uv.y);
    p += 0.045 * float2(sin(p.y * 5.0 + t * 2.1) + 0.5 * sin(p.x * 9.0 - t * 2.9), cos(p.x * 4.0 - t * 1.7) + 0.5 * sin(p.y * 8.0 + t * 2.3));          // it flows
    float3 c = float3(0.80, 0.87, 0.97);
    c = lerp(c, float3(0.52, 0.74, 1.00), Spot(p, float2(0.15 + 0.08 * sin(t), 0.12), 0.55));
    c = lerp(c, float3(0.77, 0.64, 1.00), Spot(p, float2(1.05, 0.28 + 0.08 * cos(t * 0.8)), 0.50));
    c = lerp(c, float3(0.56, 0.92, 0.93), Spot(p, float2(0.45 + 0.10 * cos(t * 0.7), 0.72), 0.45));
    c = lerp(c, float3(1.00, 0.72, 0.86), Spot(p, float2(1.15 + 0.08 * sin(t * 0.9), 0.95), 0.50));
    float s = p.x * 0.8 + p.y;                       // two soft reflections across the sheet
    c += 0.10 * (exp(-pow((s - 0.62) * 9.0, 2.0)) + 0.6 * exp(-pow((s - 1.34) * 14.0, 2.0)));
    float ripple = sin(p.x * 13.0 + 2.2 * sin(p.y * 7.0 + t * 2.4) + t * 1.6) * sin(p.y * 15.0 + 2.2 * sin(p.x * 6.0 - t * 2.0));          // light as on the floor of a pool
    c += 0.10 * POWER * pow(saturate(1.0 - abs(ripple) * 1.6), 3.0);
    float pass_ = s - frac(Time * 0.00009) * 4.5 + 0.8;          // every eleven seconds one reflection crosses the whole page
    c += 0.22 * exp(-pass_ * pass_ * 60.0);
    return saturate(c);
}

// near 1 when something big, such as a picture, begins right here in this direction; letters are too thin to count
float Big(float2 uv, float2 way)
{
    float2 px = way * (BUFFER_HEIGHT / 1080.0) * float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);
    float far = (1.0 - White(uv + px * 12.0)) * (1.0 - White(uv + px * 19.0)) * (1.0 - White(uv + px * 27.0)) * (1.0 - White(uv + px * 36.0)) * (1.0 - White(uv + px * 46.0));
    return far * (3.0 - White(uv + px * 2.0) - White(uv + px * 5.0) - White(uv + px * 9.0)) / 3.0;
}

float4 Glass(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    float4 was = tex2D(Game, uv);
    if (tex2Dlod(Page, float4(0.5, 0.5, 0.0, 0.0)).r < 0.5)
        return was;
    float low = min(was.r, min(was.g, was.b)), high = max(was.r, max(was.g, was.b));
    float w = smoothstep(0.55, 0.97, low) * (1.0 - smoothstep(0.05, 0.14, high - low));          // white and light grey, not colours
    float3 sheet = lerp(1.0, Behind(uv), 0.35 + 0.65 * POWER);
    if (low > 0.995)          // pictures stand on the glass: light above and left of them, a soft shadow below
    {
        float up = Big(uv, float2(0.0, 1.0)), left = Big(uv, float2(1.0, 0.0));
        sheet += (0.6 * up + 0.45 * left) * (1.0 - sheet);
        float3 film = 0.5 + 0.5 * cos((uv.x * 7.0 + uv.y * 5.0) + Time * 0.0009 + float3(0.0, 2.1, 4.2));
        sheet -= 0.22 * POWER * max(up, left) * (1.0 - film);          // the thin colours of a soap film
        sheet *= 1.0 - 0.13 * POWER * Big(uv, float2(0.0, -1.0));
    }
    return float4(lerp(was.rgb, was.rgb * sheet, w), was.a);
}

technique KaliGlass
{
    pass
    {
        VertexShader = Whole;
        PixelShader = Look;
        RenderTarget = Found;
    }
    pass
    {
        VertexShader = Whole;
        PixelShader = Glass;
    }
}
