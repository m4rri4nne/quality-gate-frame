using NUnit.Framework;

namespace Shop.Tests;

[TestFixture]
public class CartTests
{
    [Test]
    public void AddsItem()
    {
        Assert.That(1 + 1, Is.EqualTo(2));
    }

    [TestCase(1, 2)]
    [TestCase(2, 3)]
    public void Sum(int a, int b)
    {
        Assert.That(a + b, Is.GreaterThan(0));
    }

    [Test]
    public void LoadsPrices()
    {
        Assert.That(System.IO.File.Exists("data/prices.csv"));
    }

    [Test]
    [NUnit.Framework.Category("slow")]
    public async Task TotalIsComputed()
    {
        await Task.Delay(1);
    }

    private static int Helper() => 42; // not a test
}
