// KALI GLASS: the picture of the game behind a rounded sheet of glass. Own work, MIT like the rest of the app.
// Only the last few pixels at the edge bend, so nothing you aim at moves.
texture Back : COLOR;
sampler Game { Texture = Back; AddressU = CLAMP; AddressV = CLAMP; };

void Whole(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 uv : TEXCOORD)
{
    uv.x = (id == 2) ? 2.0 : 0.0;
    uv.y = (id == 1) ? 2.0 : 0.0;
    pos = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

// how far a point is from the rounded edge, negative inside
float Edge(float2 p, float2 half_, float r)
{
    float2 q = abs(p) - half_ + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

float4 Glass(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
    float2 size = float2(BUFFER_WIDTH, BUFFER_HEIGHT);
    float band = BUFFER_HEIGHT * 0.030;
    float round_ = BUFFER_HEIGHT * 0.050;
    float2 p = uv * size - size * 0.5;
    float d = Edge(p, size * 0.5, round_);
    float2 n = normalize(float2(Edge(p + float2(1.0, 0.0), size * 0.5, round_) - Edge(p - float2(1.0, 0.0), size * 0.5, round_),
                                Edge(p + float2(0.0, 1.0), size * 0.5, round_) - Edge(p - float2(0.0, 1.0), size * 0.5, round_)) + 0.00001);
    float k = saturate(1.0 + d / band);              // 0 inside, 1 at the edge
    float lens = k * k * k;
    float2 bent = -n * lens * band * 1.1 / size;
    float3 c;                                         // the three colours bend a little differently, as in real glass
    c.r = tex2D(Game, uv + bent * 0.90).r;
    c.g = tex2D(Game, uv + bent).g;
    c.b = tex2D(Game, uv + bent * 1.10).b;
    float light = dot(n, normalize(float2(-0.5, -1.0)));
    float rim = saturate(1.0 - abs(d + 1.6) / 1.6);
    c += lens * 0.10 + rim * (0.30 + 0.45 * abs(light));
    c *= 1.0 - 0.16 * k * k * saturate(-light);
    c = lerp(c, 0.0, saturate(d + 0.5));             // outside the rounded corners
    return float4(c, 1.0);
}

technique KaliGlass
{
    pass
    {
        VertexShader = Whole;
        PixelShader = Glass;
    }
}
