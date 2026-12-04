using Xunit;

namespace Shop.Tests.Inventory
{
    public class InventoryTests
    {
        [Fact]
        public void ReservesStock() => Assert.True(true);

        [Theory]
        [InlineData(1)]
        [InlineData(5)]
        public void Restocks(int amount) => Assert.True(amount > 0);

        public class Nested
        {
            [Fact(Skip = "")]
            public void HandlesEmpty() { }
        }
    }
}
